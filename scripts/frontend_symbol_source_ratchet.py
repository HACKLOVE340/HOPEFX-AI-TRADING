#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A page may not carry its own list of symbols — only the catalogue hook may.

Owner directive (2026-10-16): *"every page that shows symbols should show ALL
symbols, not a subset."* Twelve pages and panels failed it, each with its own
literal array of five to eight of the seventeen instruments
`api/trading.py::_SYMBOL_CATALOGUE` trades. The Trade page could not select nine
of the instruments the API would have accepted; the research, replay, strategy
and chart pages each offered a *different*, smaller universe again. Nothing
caught it because a hardcoded list looks exactly like a deliberate one.

The rule this gate enforces: a **list of four or more symbol strings** is a
universe, and a universe may only be written in the two places that are pinned to
a server-side authority by a test —

* `frontend/src/hooks/useTradeableSymbols.ts` — the traded catalogue, pinned to
  `_SYMBOL_CATALOGUE` by `tests/unit/test_instrument_specs_match_the_frontend.py`
* `frontend/src/pages/LandingPage.tsx` — the public ticker's offline default,
  pinned to `api/ws_public.py::PUBLIC_SYMBOLS` by
  `tests/unit/test_every_page_symbol_is_broadcastable.py`

Everywhere else the universe comes from `useTradeableSymbols()` (or, for the
public page, from the endpoint that reports it). Three-symbol *spelling* sets
(`['XAU/USD', 'XAUUSD', 'XAU_USD']`) are not universes and are not counted.

`--check` fails when the number of offending lists grows past
`docs/FRONTEND_SYMBOL_SOURCE_DEBT.json`. Debt may only shrink; the file is
regenerated with `--list --json`, exactly like the colour, size, shell and
drill-down ratchets beside it.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend" / "src"
DEBT_FILE = ROOT / "docs" / "FRONTEND_SYMBOL_SOURCE_DEBT.json"

#: Files allowed to hold a symbol universe, each with the test that pins it.
ALLOWED: dict[str, str] = {
    "hooks/useTradeableSymbols.ts": "pinned to _SYMBOL_CATALOGUE by tests/unit/test_instrument_specs_match_the_frontend.py",
    "pages/LandingPage.tsx": "pinned to api/ws_public.py::PUBLIC_SYMBOLS by tests/unit/test_every_page_symbol_is_broadcastable.py",
}

#: A universe is at least this many symbol strings in one literal. A pair of
#: spellings for one instrument is a set of aliases, not a universe.
MIN_UNIVERSE = 4

_PAIR = re.compile(r"""^[A-Z]{3}[/_ ][A-Z]{3}$""")
_INDEX = re.compile(r"""^(US30|US500|NAS100|GER40|UK100|JP225|HK50|USOIL|UKOIL|XAUUSD|XAGUSD|XPTUSD)$""")
#: The compact spelling (`XAUUSD`, `EURUSD`) — what the watchlist, the broker and
#: the feed config use. ``Watchlist.tsx`` held ten of these, which the first cut of
#: this scanner could not see: a 6-letter uppercase string is only a pair when it
#: ends in a currency code, and every quote currency here is one. Six-letter
#: English words (`POSTER`, `DELETE`) end in none of them, so the rule is exact
#: rather than heuristic.
_COMPACT = re.compile(r"""^[A-Z]{3}(USD|EUR|JPY|GBP|CHF|CAD|AUD|NZD)$""")

#: One array/Sets literal, captured lazily, no nested brackets.
_LIST = re.compile(r"""(?:\[|new Set\(\[)([^\[\]]{0,4000}?)(?:\]|\)\])""", re.DOTALL)
_STRING = re.compile(r"""['"]([A-Za-z0-9/_ ]{3,12})['"]""")


def _is_symbol(text: str) -> bool:
    return bool(_PAIR.match(text) or _INDEX.match(text) or _COMPACT.match(text))


def find_lists(path: Path) -> list[dict]:
    """Every literal in *path* holding four or more symbol strings."""
    rel = path.relative_to(FRONTEND).as_posix()
    if rel in ALLOWED:
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    found: list[dict] = []
    for match in _LIST.finditer(text):
        strings = [s for s in _STRING.findall(match.group(1)) if _is_symbol(s)]
        # Deduplicate: `PUBLIC_SYMBOLS` in a loop is one universe, not four.
        unique = sorted(set(strings))
        if len(unique) >= MIN_UNIVERSE:
            line = text[: match.start()].count("\n") + 1
            found.append(
                {
                    "file": rel,
                    "line": line,
                    "count": len(unique),
                    "symbols": unique[:20],
                }
            )
    return found


def scan() -> list[dict]:
    rows: list[dict] = []
    for path in sorted(FRONTEND.rglob("*.ts")) + sorted(FRONTEND.rglob("*.tsx")):
        if "__tests__" in path.parts or path.name.endswith(".test.ts") or path.name.endswith(".test.tsx"):
            continue
        rows.extend(find_lists(path))
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="fail when the number of lists grew")
    ap.add_argument("--list", action="store_true", help="print every list found")
    ap.add_argument("--json", action="store_true", help="print the ledger form")
    ap.add_argument("--selftest", action="store_true", help="prove the scanner can see a violation")
    args = ap.parse_args(argv)

    if args.selftest:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            probe = Path(tmp) / "Probe.tsx"
            probe.write_text("const SYMBOLS = ['XAU/USD', 'EUR/USD', 'GBP/USD', 'USD/JPY'];\n")
            globals()["FRONTEND"] = Path(tmp)
            try:
                caught = find_lists(probe)
            finally:
                globals()["FRONTEND"] = FRONTEND
        if not caught:
            print("frontend_symbol_source_ratchet: selftest FAILED — the scanner missed a four-symbol literal")
            return 1
        print("frontend_symbol_source_ratchet: selftest passed — a four-symbol literal is caught")
        return 0

    rows = scan()

    if args.json:
        print(json.dumps({"count": len(rows), "lists": rows}, indent=2, sort_keys=True))
        return 0

    if args.list:
        for row in rows:
            print(f"  {row['file']}:{row['line']}  {row['count']} symbols — {', '.join(row['symbols'][:6])}…")
        print(f"{len(rows)} symbol list(s) outside {', '.join(sorted(ALLOWED))}")
        return 0

    baseline = 0
    if DEBT_FILE.exists():
        baseline = int(json.loads(DEBT_FILE.read_text(encoding="utf-8")).get("count", 0))

    if len(rows) > baseline:
        print(
            f"frontend_symbol_source_ratchet: FAIL — {len(rows)} hardcoded symbol list(s), "
            f"baseline {baseline}. A universe belongs in useTradeableSymbols() (or, for the public "
            "page, in the endpoint that reports it). Offenders:"
        )
        for row in rows:
            print(f"  {row['file']}:{row['line']}  {row['count']} symbols")
        return 1

    print(f"frontend_symbol_source_ratchet: OK — {len(rows)} hardcoded symbol list(s), baseline {baseline}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
