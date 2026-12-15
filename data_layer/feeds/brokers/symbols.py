# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Per-source symbol maps: the broker's own name to one canonical symbol.

Each source names instruments its own way (OANDA ``XAU_USD``, MT5 ``XAUUSD``
or a broker suffix such as ``XAUUSD.r``, ccxt ``BTC/USD``). A quote is only
stored when its raw name is in the map: an unmapped name is refused, never
guessed, because a guessed name is how one instrument is read as another.

A crypto pair quoted in a stablecoin (``BTC/USDT``) is NOT ``BTCUSD``; it maps
to ``BTCUSDT`` and is cross-checked only against other ``BTCUSDT`` quotes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from .types import InstrumentClass


@dataclass(frozen=True)
class SymbolSpec:
    canonical: str
    instrument_class: InstrumentClass
    price_scale: float = 1.0  # multiply the source's price by this to get the canonical unit


#: The platform's eleven symbols and their instrument classes.
PLATFORM_SYMBOLS: dict[str, InstrumentClass] = {
    "XAUUSD": InstrumentClass.SPOT_METAL,
    "XAGUSD": InstrumentClass.SPOT_METAL,
    "EURUSD": InstrumentClass.SPOT_FX,
    "GBPUSD": InstrumentClass.SPOT_FX,
    "USDJPY": InstrumentClass.SPOT_FX,
    "USDCHF": InstrumentClass.SPOT_FX,
    "AUDUSD": InstrumentClass.SPOT_FX,
    "NZDUSD": InstrumentClass.SPOT_FX,
    "USDCAD": InstrumentClass.SPOT_FX,
    "BTCUSD": InstrumentClass.CRYPTO,
    "ETHUSD": InstrumentClass.CRYPTO,
}


def _oanda_name(sym: str) -> str:
    return f"{sym[:3]}_{sym[3:]}"


def _slash_name(sym: str) -> str:
    return f"{sym[:3]}/{sym[3:]}"


def default_map(source: str) -> dict[str, SymbolSpec]:
    """The default raw-name map for a source. Operators extend it per broker."""
    out: dict[str, SymbolSpec] = {}
    for sym, klass in PLATFORM_SYMBOLS.items():
        spec = SymbolSpec(sym, klass)
        if source == "oanda":
            out[_oanda_name(sym)] = spec
        elif source in ("mt5", "paper"):
            out[sym] = spec
        elif source == "ibkr":
            # IBKR cash contracts are named by base currency; metals by pair.
            if klass is InstrumentClass.SPOT_FX or klass is InstrumentClass.SPOT_METAL:
                out[sym] = spec
        elif source == "ccxt" and klass is InstrumentClass.CRYPTO:
            out[_slash_name(sym)] = spec
        elif source in ("binance", "bybit") and klass is InstrumentClass.CRYPTO:
            base = sym[:3]
            usdt = SymbolSpec(f"{base}USDT", InstrumentClass.CRYPTO)
            out[f"{base}USDT" if source == "binance" else f"{base}/USDT"] = usdt
        # alpaca: none of the platform symbols are on its stock quote endpoint
    return out


class SymbolMap:
    def __init__(self, source: str, mapping: Mapping[str, SymbolSpec] | None = None) -> None:
        self.source = source
        self._map = dict(default_map(source) if mapping is None else mapping)
        for raw, spec in self._map.items():
            if not raw or not spec.canonical:
                raise ValueError(f"{source}: empty symbol in map")
            if not spec.price_scale > 0:
                raise ValueError(f"{source}: price_scale for {raw} must be positive")

    def resolve(self, raw_symbol: str) -> SymbolSpec | None:
        return self._map.get(raw_symbol)

    def raw_for(self, canonical: str) -> list[str]:
        return [raw for raw, spec in self._map.items() if spec.canonical == canonical]

    def raw_symbols(self) -> list[str]:
        return list(self._map)
