# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""A symbol universe may only be declared where a test pins it to the server.

Owner directive, 2026-10-16: *"every page that shows symbols should show ALL
symbols, not a subset."* Sixteen files failed it, each with its own array of five
to eight of the seventeen instruments `api/trading.py::_SYMBOL_CATALOGUE` trades.
The trading page could not select nine of the symbols the API would have accepted;
the research, replay, strategy and chart pages each offered a different, smaller
universe again; `Watchlist.tsx` could not watch seven of them; `PriceAlerts.tsx`
could not alert on them. Nothing caught it because a hardcoded list looks exactly
like a deliberate one.

`scripts/frontend_symbol_source_ratchet.py` is the control. It had to clear two
hurdles of its own before it could be trusted:

* its first cut matched slash pairs only, so `Watchlist.tsx` — whose ten symbols
  are in the compact spelling — was invisible to it. The scanner now treats a
  six-letter code ending in a currency suffix as a pair, and the test below fails
  if that rule is removed;
* a ratchet with no test and no hook is measured by nobody, which is how the
  drill-down ratchet spent a week reporting debt against an empty baseline. The
  last tests here run it the way the hook runs it and check the committed record
  still describes a real tree.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "frontend_symbol_source_ratchet.py"
DEBT = REPO / "docs" / "FRONTEND_SYMBOL_SOURCE_DEBT.json"

HOOK_TS = REPO / "frontend" / "src" / "hooks" / "useTradeableSymbols.ts"
LANDING_TSX = REPO / "frontend" / "src" / "pages" / "LandingPage.tsx"
CATALOGUE_PIN = REPO / "tests" / "unit" / "test_instrument_specs_match_the_frontend.py"
BROADCAST_PIN = REPO / "tests" / "unit" / "test_every_page_symbol_is_broadcastable.py"


def _load(frontend: Path, debt: Path) -> ModuleType:
    """Import the script with its tree and baseline pointed elsewhere."""
    spec = importlib.util.spec_from_file_location("symbol_source_ratchet", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.FRONTEND = frontend
    mod.DEBT_FILE = debt
    return mod


def _tree(tmp_path: Path, files: dict[str, str]) -> tuple[Path, Path]:
    src = tmp_path / "frontend" / "src"
    for rel, body in files.items():
        target = src / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    return src, tmp_path / "DEBT.json"


def _run(mod: ModuleType, monkeypatch: pytest.MonkeyPatch, *args: str) -> int:
    monkeypatch.setattr(sys, "argv", ["frontend_symbol_source_ratchet.py", *args])
    return mod.main()


def test_a_four_symbol_array_is_a_universe(tmp_path: Path) -> None:
    src, debt = _tree(tmp_path, {"pages/Alpha.tsx": "const SYMBOLS = ['XAU/USD', 'EUR/USD', 'GBP/USD', 'USD/JPY'];\n"})
    mod = _load(src, debt)
    found = mod.scan()
    assert [f["count"] for f in found] == [4], "the scanner must see a four-symbol literal"


def test_the_compact_watchlist_shape_is_a_universe(tmp_path: Path) -> None:
    """`Watchlist.tsx`'s ten symbols are compact, and the first cut missed them."""
    src, debt = _tree(
        tmp_path,
        {"pages/Beta.tsx": "const AVAILABLE = ['XAUUSD', 'EURUSD', 'GBPUSD', 'USDJPY'];\n"},
    )
    mod = _load(src, debt)
    assert [f["count"] for f in mod.scan()] == [4], (
        "a compact pair list is a universe; the length-only spelling rule was how "
        "seven traded instruments stayed unwatchable"
    )


def test_a_pair_of_spellings_is_not_a_universe(tmp_path: Path) -> None:
    """Three spellings of one instrument must not read as a universe."""
    src, debt = _tree(
        tmp_path,
        {"hooks/spellings.ts": "const GOLD = ['XAU/USD', 'XAUUSD', 'XAU_USD'];\n"},
    )
    mod = _load(src, debt)
    assert mod.scan() == []


def test_a_six_letter_word_is_not_a_symbol(tmp_path: Path) -> None:
    """The rule is a currency suffix, not 'six capital letters'."""
    src, debt = _tree(
        tmp_path,
        {"pages/Gamma.tsx": "const STATES = ['POSTER', 'DELETE', 'STRICT', 'MODEST'];\n"},
    )
    mod = _load(src, debt)
    assert mod.scan() == [], "six-letter English words are not currency pairs"


def test_the_committed_tree_declares_no_universe_outside_the_two_pinned_files() -> None:
    """The floor: this is the state the sixteen-file repair produced."""
    mod = _load(REPO / "frontend" / "src", DEBT)
    found = mod.scan()
    assert found == [], "a page declared its own symbol universe again: " + ", ".join(
        f"{f['file']}:{f['line']} ({f['count']})" for f in found
    )


def test_the_committed_baseline_describes_this_tree() -> None:
    """A baseline nobody re-measures is a number, not a control."""
    recorded = json.loads(DEBT.read_text(encoding="utf-8"))
    mod = _load(REPO / "frontend" / "src", DEBT)
    assert recorded["count"] == len(mod.scan())


def test_the_ratchet_refuses_a_new_list(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src, debt = _tree(tmp_path, {"pages/Delta.tsx": "const SYMBOLS = ['XAU/USD', 'EUR/USD', 'GBP/USD', 'USD/JPY'];\n"})
    debt.write_text(json.dumps({"count": 0}), encoding="utf-8")
    mod = _load(src, debt)
    assert _run(mod, monkeypatch, "--check") == 1


def test_the_ratchet_passes_at_the_committed_count(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src, debt = _tree(tmp_path, {"pages/Delta.tsx": "const NONE = ['A/B'];\n"})
    debt.write_text(json.dumps({"count": 0}), encoding="utf-8")
    mod = _load(src, debt)
    assert _run(mod, monkeypatch, "--check") == 0


def test_both_allowed_files_carry_a_pin_to_a_server_authority() -> None:
    """The two exemptions are not exemptions — each is pinned to the server."""
    assert HOOK_TS.exists(), "the ratchet exempts a hook that does not exist"
    assert LANDING_TSX.exists(), "the ratchet exempts a page that does not exist"

    pin = BROADCAST_PIN.read_text(encoding="utf-8")
    assert "useTradeableSymbols" in pin, "nothing pins the hook's offline table to api/trading.py::_SYMBOL_CATALOGUE"
    assert LANDING_TSX.name in pin and "PUBLIC_SYMBOLS" in pin, (
        "nothing pins the public ticker's default to api/ws_public.py::PUBLIC_SYMBOLS"
    )
    assert CATALOGUE_PIN.exists(), (
        "the instrument-spec fallback table's drift test is gone; useInstrumentSpecs.ts would be a second opinion again"
    )
