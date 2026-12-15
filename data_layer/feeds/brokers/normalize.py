# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Turn an adapter's fields into one :class:`BrokerQuote` schema.

* symbol: the source's raw name through its :class:`SymbolMap`; unmapped is refused.
* time: always UTC. Epoch numbers are read in the unit the adapter declares,
  or by magnitude (s, ms, us, ns). A naive datetime or a time string without
  an offset is NOT guessed: the quote keeps receipt time and is flagged.
* units: prices are multiplied by the map's ``price_scale``.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timedelta
from typing import Any

from .symbols import SymbolMap
from .types import UTC, BrokerQuote, FeedEvent, FeedEventKind, QuoteQuality

_UNIT_DIVISOR = {"s": 1.0, "ms": 1e3, "us": 1e6, "ns": 1e9}
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_FRACTION = re.compile(r"\.(\d+)")


def parse_source_time(value: Any, unit: str | None = None) -> tuple[datetime | None, str | None]:
    """Return (UTC time, flag). The flag names why a time was not used."""
    if value is None or value == "":
        return None, None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return None, "naive_source_time"
        return value.astimezone(UTC), None
    if isinstance(value, bool):
        return None, "unreadable_source_time"
    if isinstance(value, (int, float)):
        num = float(value)
        if not math.isfinite(num) or num <= 0:
            return None, "unreadable_source_time"
        if unit is None:
            unit = "ns" if num > 1e17 else "us" if num > 1e14 else "ms" if num > 1e11 else "s"
        divisor = _UNIT_DIVISOR.get(unit)
        if divisor is None:
            return None, "unreadable_source_time"
        try:
            # Integers are exact: no float rounding of ns or us stamps.
            micros = value * 1_000_000 // int(divisor) if isinstance(value, int) else round(num / divisor * 1_000_000)
            return _EPOCH + timedelta(microseconds=micros), None
        except (OverflowError, OSError, ValueError):
            return None, "unreadable_source_time"
    if isinstance(value, str):
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        # OANDA sends nanosecond fractions; datetime keeps microseconds.
        text = _FRACTION.sub(lambda m: "." + m.group(1)[:6], text, count=1)
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None, "unreadable_source_time"
        if parsed.tzinfo is None:
            return None, "naive_source_time"
        return parsed.astimezone(UTC), None
    return None, "unreadable_source_time"


def _scaled(value: Any, scale: float) -> float | None:
    if value is None:
        return None
    return float(value) * scale


def normalise(
    *,
    source: str,
    feed_id: str,
    environment: str,
    independent: bool,
    symbols: SymbolMap,
    raw_symbol: str,
    fields: dict[str, Any],
    received_at: datetime,
    seq: int,
) -> tuple[BrokerQuote | None, list[FeedEvent]]:
    if received_at.tzinfo is None:
        raise ValueError("received_at must be timezone-aware")
    received_at = received_at.astimezone(UTC)
    spec = symbols.resolve(raw_symbol)
    if spec is None:
        return None, [FeedEvent(received_at, feed_id, None, FeedEventKind.UNMAPPED_SYMBOL, raw_symbol)]

    flags: list[str] = list(fields.get("flags") or ())
    s = spec.price_scale
    bid = _scaled(fields.get("bid"), s)
    ask = _scaled(fields.get("ask"), s)
    last = _scaled(fields.get("last"), s)
    given_mid = _scaled(fields.get("mid"), s)

    exchange_ts, time_flag = parse_source_time(fields.get("ts"), fields.get("ts_unit"))
    if time_flag:
        flags.append(time_flag)

    if bid is not None and ask is not None:
        mid = (bid + ask) / 2.0
    elif given_mid is not None:
        mid = given_mid
        if bid is not None or ask is not None:
            flags.append("one_sided")
            bid = ask = None
        elif "mid_only" not in flags:
            flags.append("mid_only")
    else:
        return None, [FeedEvent(received_at, feed_id, spec.canonical, FeedEventKind.BAD_TICK, "no bid/ask or mid")]

    quote = BrokerQuote(
        source=source,
        feed_id=feed_id,
        environment=environment,
        independent=independent,
        symbol=spec.canonical,
        raw_symbol=raw_symbol,
        instrument_class=spec.instrument_class,
        bid=bid,
        ask=ask,
        mid=mid,
        received_ts=received_at,
        exchange_ts=exchange_ts,
        seq=seq,
        bid_size=fields.get("bid_size"),
        ask_size=fields.get("ask_size"),
        last=last,
        volume=fields.get("volume"),
        quality=QuoteQuality.GOOD,
        flags=tuple(flags),
    )
    return quote, []
