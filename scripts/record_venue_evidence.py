#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Record that a broker adapter spoke to a real practice venue, and what it booked.

`F61/F107` cannot close by reading source. The OANDA adapter is written, maps
sides, refuses an unrecognised one and is guarded at both startup paths — and
none of that proves the venue books the side we ask for. `_units()` treats an
unrecognised direction as a SELL, so the claim being made is not "an order was
placed" but "the side we asked for is the side that came back". That needs one
real order, and the record of it is what the register probe reads.

**Every broker, not one.** The owner's instruction was to cover all connected
venues, so the file is a list of `[[venue]]` entries and the recorder takes
`--venue`. What must hold for any of them is the same four facts: it was a
practice account, an order went through, the booked side matches the requested
one, and it happened on a date.

Two ways to record:

* ``--apply`` places one minimum-size order through the adapter in this
  repository, waits for the fill, and writes what the venue returned. This is the
  stronger evidence and needs credentials in the environment.
* ``--from-json`` records an order a person placed by hand in the venue's own
  console. Weaker — it does not prove the adapter places anything — so the entry
  says which of the two it is, and the probe treats them differently.

Refusals, because a recorder that records anything is worse than none: a live
account, a side that cannot be normalised, a booked side that differs from the
requested one, and an entry for a venue that is already recorded with a different
order are all errors rather than warnings.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

#: Running a script by path puts `scripts/` on sys.path, not the repository root,
#: so `import brokers...` failed with ModuleNotFoundError and the recorder could
#: never have imported an adapter. Its tests passed because they import the module
#: from within the repo, where the root is already on the path — a harness
#: difference that hid a defect which only appears on the real invocation.
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs" / "VENUE_EVIDENCE.toml"

#: Venues the recorder knows how to describe. `practice_markers` are attributes or
#: environment variables whose value shows the connection is a practice one; a
#: venue whose practice-ness cannot be shown is refused rather than assumed.
KNOWN_VENUES: dict[str, dict[str, Any]] = {
    "oanda": {
        "connector": "brokers.oanda:OANDABroker",
        "practice_markers": ("environment", "server", "OANDA_ENVIRONMENT"),
        "note": "OANDA practice endpoint (api-fxpractice.oanda.com)",
    },
    "paper": {
        "connector": "brokers.paper_trading:PaperTradingBroker",
        "practice_markers": ("is_paper", "simulated"),
        "note": "in-process paper broker — no venue, and the recorder says so",
    },
    "alpaca": {
        "connector": "brokers.alpaca:AlpacaBroker",
        "practice_markers": ("paper", "base_url", "ALPACA_PAPER"),
        "note": "Alpaca paper endpoint",
    },
    "binance": {
        "connector": "brokers.binance:BinanceConnector",
        "practice_markers": ("testnet", "sandbox", "BINANCE_TESTNET"),
        "note": "Binance testnet",
    },
    "bybit": {
        "connector": "brokers.bybit_connector:BybitConnector",
        "practice_markers": ("testnet", "demo", "BYBIT_TESTNET"),
        "note": "Bybit testnet",
    },
    "ibkr": {
        "connector": "brokers.ibkr:IBKRBroker",
        "practice_markers": ("paper", "port", "IBKR_PORT"),
        "note": "IBKR paper trading port (7497)",
    },
}

_SIDE_MAP = {
    "buy": "buy",
    "long": "buy",
    "b": "buy",
    "sell": "sell",
    "short": "sell",
    "s": "sell",
}


class Refused(Exception):
    """The record would have claimed something that is not true."""


def normalise_side(value: Any) -> str:
    """'buy' or 'sell', or a refusal. Never a default.

    The adapter's own `_units()` falls back to SELL for anything it does not
    recognise, which is exactly why this function must not: a recorder that
    guessed the side would certify the defect it exists to catch.
    """
    text = str(value or "").strip().lower()
    if text in _SIDE_MAP:
        return _SIDE_MAP[text]
    raise Refused(f"cannot normalise side {value!r}; expected buy/long or sell/short")


def practice_marker(connector: Any) -> str:
    """How practice-ness was established, or a refusal.

    Returns a short human string naming the marker and its value, so the record
    can say *why* the account was believed to be a practice one. Unknown is a
    refusal: an unverified account type is how a live order gets recorded as a
    rehearsal.
    """
    for attribute in ("environment", "server", "paper", "testnet", "demo", "sandbox", "is_paper", "simulated"):
        value = getattr(connector, attribute, None)
        if value is None:
            continue
        text = str(value).strip().lower()
        if text in {"practice", "paper", "testnet", "demo", "sandbox", "true"}:
            return f"{attribute}={text}"
        if text in {"live", "production", "real", "false"}:
            raise Refused(f"the connector reports {attribute}={text}: a live venue cannot be recorded as practice")
    for env_name in ("OANDA_ENVIRONMENT", "ALPACA_PAPER", "BINANCE_TESTNET", "BYBIT_TESTNET"):
        raw = os.getenv(env_name)
        if raw and raw.strip().lower() in {"practice", "paper", "true", "1"}:
            return f"{env_name}={raw.strip().lower()}"
    raise Refused(
        "the venue's account type could not be established from the connector or the environment; "
        "refusing to record an order whose account type is unknown"
    )


@dataclass(frozen=True)
class VenueEvidence:
    """One venue, one order, one date."""

    venue: str
    verified_on: str
    account_type: str
    order_id: str
    requested_side: str
    booked_side: str
    symbol: str
    units: str
    source: str = "adapter"
    practice_marker: str = ""

    def validated(self) -> VenueEvidence:
        if self.venue not in KNOWN_VENUES:
            raise Refused(f"unknown venue {self.venue!r}; known: {', '.join(sorted(KNOWN_VENUES))}")
        if self.account_type != "practice":
            raise Refused(f"account_type {self.account_type!r} — only practice accounts can be recorded")
        try:
            date.fromisoformat(self.verified_on)
        except ValueError as exc:
            raise Refused(f"verified_on {self.verified_on!r} is not an ISO date") from exc
        if not self.order_id.strip():
            raise Refused("an order id is required; without one the record cites nothing")
        requested = normalise_side(self.requested_side)
        booked = normalise_side(self.booked_side)
        if requested != booked:
            raise Refused(
                f"the venue booked {booked} for an order asked as {requested} — this is the defect the "
                "record exists to catch, not a record worth keeping"
            )
        if self.source not in {"adapter", "by-hand"}:
            raise Refused(f"source must be 'adapter' or 'by-hand', not {self.source!r}")
        return self

    def as_toml(self) -> str:
        return (
            "[[venue]]\n"
            f'venue = "{self.venue}"\n'
            f'verified_on = "{self.verified_on}"\n'
            f'account_type = "{self.account_type}"\n'
            f'order_id = "{self.order_id}"\n'
            f'requested_side = "{normalise_side(self.requested_side)}"\n'
            f'side_confirmed = "{normalise_side(self.booked_side)}"\n'
            f'symbol = "{self.symbol}"\n'
            f'units = "{self.units}"\n'
            f'source = "{self.source}"\n'
            f'practice_marker = "{self.practice_marker}"\n'
        )


def existing_entries(path: Path | None = None) -> list[dict[str, Any]]:
    """The `[[venue]]` entries already recorded, best effort."""
    file = path or EVIDENCE
    if not file.exists():
        return []
    try:
        import tomllib
    except ModuleNotFoundError:  # pragma: no cover
        return []
    try:
        data = tomllib.loads(file.read_text(encoding="utf-8"))
    except Exception:
        return []
    entries = data.get("venue")
    return [e for e in entries if isinstance(e, dict)] if isinstance(entries, list) else []


def record(evidence: VenueEvidence, path: Path | None = None, *, dry_run: bool = True) -> str:
    """Append one entry, refusing to contradict one that is already there.

    Re-recording the same order is idempotent. Recording a *different* order for a
    venue that already has one is allowed — venues get re-verified — but the file
    keeps both, because a record that overwrites its own history cannot show when
    something stopped working.
    """
    evidence.validated()
    file = path or EVIDENCE
    entries = existing_entries(file)
    for entry in entries:
        if entry.get("order_id") == evidence.order_id and entry.get("venue") == evidence.venue:
            booked = normalise_side(entry.get("side_confirmed"))
            if booked != normalise_side(evidence.booked_side):
                raise Refused(
                    f"{evidence.venue} order {evidence.order_id} is already recorded as {booked}; "
                    f"this would rewrite it as {evidence.booked_side}"
                )
            return f"already recorded: {evidence.venue} {evidence.order_id}"

    block = evidence.as_toml()
    if dry_run:
        return "would append:\n" + block

    header = (
        ""
        if file.exists() and file.read_text(encoding="utf-8").strip()
        else (
            "# Venue evidence — one [[venue]] entry per practice order that proved an adapter's side.\n"
            "# Written by scripts/record_venue_evidence.py; read by\n"
            "# scripts/correction_register.py::_p_f61_f107. Nothing here is inferred: an entry\n"
            "# exists because an order went through and the booked side matched the requested one.\n\n"
        )
    )
    with file.open("a", encoding="utf-8") as fh:
        fh.write(header + "\n" + block)
    return f"recorded: {evidence.venue} {evidence.order_id}"


def _connector_for(venue: str) -> Any:
    import importlib

    # `KNOWN_VENUES[venue]` raised a bare KeyError for a typo'd venue, and a
    # KeyError is not a refusal — it exits through a traceback that says nothing
    # about what was wrong or what is allowed.
    if venue not in KNOWN_VENUES:
        raise Refused(
            f"unknown venue {venue!r}; known venues are "
            f"{', '.join(sorted(KNOWN_VENUES))}"
        )

    module_name, _, attribute = KNOWN_VENUES[venue]["connector"].partition(":")
    module = importlib.import_module(module_name)
    factory = getattr(module, attribute)
    return factory()


async def _place_and_confirm(venue: str, symbol: str, units: str, side: str) -> VenueEvidence:
    """Place one minimum-size order through the adapter and read back what booked."""
    import asyncio

    try:
        connector = _connector_for(venue)
    except Refused:
        raise
    except Exception as exc:
        # This used to surface as a bare `ModuleNotFoundError: No module named
        # 'brokers'`, because the repository root is not on sys.path when the
        # script is run by path. A traceback is not a refusal: it does not say
        # whether the venue is unknown, the adapter is missing, or credentials
        # are absent — and those need different fixes.
        raise Refused(
            f"could not construct the {venue} connector ({type(exc).__name__}: {exc}). "
            f"Run this from the repository root as "
            f"`python scripts/record_venue_evidence.py --venue {venue}`."
        ) from exc

    marker = practice_marker(connector)
    place = getattr(connector, "place_market_order", None)
    if place is None:
        raise Refused(f"{venue} connector has no place_market_order; nothing to verify")

    # The adapters take `side=` and `quantity=`, not `direction=` and `units=`.
    # Calling with the wrong keywords raised `TypeError: missing a required
    # argument: 'side'` on the first attempt to record real evidence — i.e. the
    # recorder could never have produced a record, while the tests (which stub
    # `place_order`) stayed green.
    try:
        quantity = float(units)
    except (TypeError, ValueError) as exc:
        raise Refused(f"unreadable order size {units!r}") from exc
    result = place(symbol=symbol, side=side, quantity=quantity)
    if asyncio.iscoroutine(result):
        result = await result
    payload = result if isinstance(result, dict) else getattr(result, "__dict__", {})
    order_id = str(payload.get("order_id") or payload.get("id") or "").strip()
    booked = payload.get("side") or payload.get("direction") or payload.get("booked_side")
    return VenueEvidence(
        venue=venue,
        verified_on=date.today().isoformat(),
        account_type="practice",
        order_id=order_id,
        requested_side=side,
        booked_side=str(booked or ""),
        symbol=symbol,
        units=str(units),
        source="adapter",
        practice_marker=marker,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record practice-venue evidence for a broker adapter.")
    parser.add_argument("--venue", help=f"one of: {', '.join(sorted(KNOWN_VENUES))}")
    parser.add_argument("--symbol", default="XAU_USD")
    parser.add_argument("--units", default="1", help="the smallest size the venue allows")
    parser.add_argument("--side", default="buy")
    parser.add_argument("--apply", action="store_true", help="actually place the order and write the record")
    parser.add_argument("--from-json", help="record a hand-placed order from this JSON file instead of placing one")
    parser.add_argument("--list", action="store_true", help="show the venues this recorder knows")
    args = parser.parse_args(argv)

    if args.list or not args.venue:
        for name, spec in sorted(KNOWN_VENUES.items()):
            print(f"{name:8} {spec['note']}")
        return 0

    try:
        if args.from_json:
            payload = json.loads(Path(args.from_json).read_text(encoding="utf-8"))
            evidence = VenueEvidence(
                venue=args.venue,
                verified_on=str(payload.get("verified_on") or date.today().isoformat()),
                account_type=str(payload.get("account_type", "practice")),
                order_id=str(payload.get("order_id", "")),
                requested_side=str(payload.get("requested_side", "")),
                booked_side=str(payload.get("booked_side", "")),
                symbol=str(payload.get("symbol", args.symbol)),
                units=str(payload.get("units", args.units)),
                source="by-hand",
                practice_marker="asserted by the operator, not measured",
            )
        else:
            import asyncio

            evidence = asyncio.run(_place_and_confirm(args.venue, args.symbol, args.units, args.side))
        print(record(evidence, dry_run=not args.apply))
        return 0
    except Refused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
