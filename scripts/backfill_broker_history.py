#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Pull a broker's price history into our own store (``data_layer.history``).

Dry run by default: prints what would be asked for and what is already stored.
``--apply`` runs the backfill and needs ``BAR_BACKFILL_ENABLED=true``.

    python scripts/backfill_broker_history.py --source oanda --symbol XAUUSD=XAU_USD --timeframes M1,H1,D1,W1,MN1
    python scripts/backfill_broker_history.py --source ccxt:binance --symbol BTCUSD=BTC/USDT --apply
    python scripts/backfill_broker_history.py --consolidate XAUUSD --timeframes H1

Sources: ``oanda`` (OANDA_ACCOUNT_ID / OANDA_API_KEY, practice by default,
``OANDA_ENV``), ``ibkr`` (read-only data connection to IBKR_HOST / IBKR_PORT
with IBKR_DATA_CLIENT_ID, intraday only), ``ccxt:<exchange>`` (public candles, no key). Read only: no
order is placed. Check each broker's market-data terms before storing its data.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from data_layer.history import (
    ALL_TIMEFRAMES,
    Backfiller,
    BackfillDisabled,
    CcxtHistory,
    HistoryStore,
    IbkrHistory,
    OandaHistory,
    Timeframe,
    consolidate,
)


async def _source(name: str):
    if name == "oanda":
        from brokers.oanda_broker import OandaBroker

        broker = OandaBroker(
            {"login": "${OANDA_ACCOUNT_ID:}", "password": "${OANDA_API_KEY:}", "server": "${OANDA_ENV:practice}"}
        )
        if not await broker.connect():
            raise SystemExit("OANDA did not connect; check OANDA_ACCOUNT_ID, OANDA_API_KEY and OANDA_ENV")
        return OandaHistory(broker), broker
    if name == "ibkr":
        import ib_insync  # type: ignore[import-not-found]

        ib = ib_insync.IB()
        # A data-only connection with its own client id, never the execution broker's.
        await ib.connectAsync(
            os.getenv("IBKR_HOST", "127.0.0.1"),
            int(os.getenv("IBKR_PORT", "7497")),
            clientId=int(os.getenv("IBKR_DATA_CLIENT_ID", "91")),
            readonly=True,
        )

        def contract_for(raw: str):
            if len(raw) == 6 and raw.isalpha() and not raw.startswith("XA"):
                return ib_insync.Forex(raw)
            return ib_insync.CFD(raw, "SMART", "USD")

        return IbkrHistory(ib, contract_for), _IbClose(ib)
    if name.startswith("ccxt:"):
        import ccxt  # type: ignore[import-not-found]

        exchange = getattr(ccxt, name.split(":", 1)[1])({"enableRateLimit": True})
        return CcxtHistory(exchange, name), None
    raise SystemExit(f"unknown source {name!r}; use oanda, ibkr or ccxt:<exchange>")


class _IbClose:
    def __init__(self, ib) -> None:
        self._ib = ib

    async def disconnect(self) -> None:
        self._ib.disconnect()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source")
    ap.add_argument("--symbol", action="append", default=[], help="OURS=BROKERS, e.g. XAUUSD=XAU_USD")
    ap.add_argument("--timeframes", default=",".join(t.value for t in ALL_TIMEFRAMES))
    ap.add_argument("--session", default="24x7", choices=["24x7", "24x5"])
    ap.add_argument("--recheck-earliest", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--consolidate", metavar="SYMBOL")
    ap.add_argument("--priority", default="", help="comma list of sources, best first")
    args = ap.parse_args()
    tfs = [Timeframe.parse(t) for t in args.timeframes.split(",") if t]
    store = HistoryStore()

    if args.consolidate:
        for tf in tfs:
            out = consolidate(
                store,
                args.consolidate,
                tf,
                priority=[p for p in args.priority.split(",") if p] or None,
                session=args.session,
            )
            print(
                json.dumps(
                    {
                        "timeframe": tf.value,
                        "bars": len(out.bars),
                        "filled_from": out.filled_from,
                        "ranking": [s.__dict__ for s in out.ranking],
                        "refused": out.refused,
                        "disagreements": len(out.disagreements),
                    },
                    default=str,
                )
            )
        return 0

    if not args.source or not args.symbol:
        ap.error("--source and at least one --symbol are needed")
    symbols = dict(s.split("=", 1) for s in args.symbol)
    if not args.apply:
        for sym in symbols:
            for tf in tfs:
                print(
                    args.source,
                    sym,
                    tf.value,
                    "stored:",
                    store.bounds(args.source, sym, tf),
                    "start reached:",
                    store.state(args.source, sym, tf).earliest_reached,
                )
        print("dry run; pass --apply (with BAR_BACKFILL_ENABLED=true) to fetch")
        return 0
    try:
        bf = Backfiller.from_env(store, session_for=lambda _s: args.session)
    except BackfillDisabled as exc:
        print(exc, file=sys.stderr)
        return 2

    async def go() -> list:
        source, broker = await _source(args.source)
        try:
            return await bf.run(source, symbols, tfs, recheck_earliest=args.recheck_earliest)
        finally:
            if broker is not None:
                await broker.disconnect()

    reports = asyncio.run(go())
    for r in reports:
        print(json.dumps(r.__dict__, default=str))
    return 1 if any(r.error for r in reports) else 0


if __name__ == "__main__":
    raise SystemExit(main())
