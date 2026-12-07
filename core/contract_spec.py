"""One versioned contract spec: what a "lot" is, per instrument (D7, owner decision 2026-11-29).

The platform counts quantity in instrument UNITS everywhere it values a
position (notional = quantity x price, so 1 unit of XAUUSD is 1 oz). Venues,
fees and margin talk in LOTS. Before this module the paper broker divided
every quantity by an FX 100,000-unit lot whatever the instrument (D6), while
the API's "lots" meant units -- three meanings of one word.

The owner's rule: a lot is defined per instrument by this spec --
XAUUSD = 100 oz, FX = 100,000 units of the base currency -- and commission,
margin and P&L read it. An instrument the spec does not list is refused
(:class:`UnknownInstrumentError`), never given a default lot.

Bump ``CONTRACT_SPEC_VERSION`` whenever a row changes, so a record that stored
a lot-derived figure can say which spec produced it.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

__all__ = [
    "CONTRACT_SPEC_VERSION",
    "ContractSpec",
    "UnknownInstrumentError",
    "contract_spec",
    "lots_to_units",
    "margin_required",
    "units_per_lot",
    "units_to_lots",
]

CONTRACT_SPEC_VERSION = "2026-11-30.1"  # .1: BTCUSD/ETHUSD/XAGUSD rows (owner decision)


class UnknownInstrumentError(KeyError):
    """The contract spec has no row for this instrument; nothing is assumed."""


@dataclass(frozen=True)
class ContractSpec:
    symbol: str
    units_per_lot: int
    unit: str  # what one quantity unit is: "oz" or the FX base currency
    #: Initial margin as a fraction of notional for the PAPER account. 0.02 is
    #: the platform's existing paper basis (it was a flat constant in
    #: api/trading.py); now per instrument so the owner can set each.
    paper_margin_rate: Decimal = Decimal("0.02")
    #: True while paper_margin_rate is the 0.02 placeholder and not a rate the
    #: owner has set for this instrument (owner decision 2026-11-30).
    #: Owner decision 2026-12-07 (MASTER_OUTSTANDING §A33.4): XAUUSD takes
    #: OANDA's published margin and commission. Not applied yet: www.oanda.com
    #: was unreachable from the agent's network, and no figure is invented.
    margin_rate_is_placeholder: bool = True


_FX = ("EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD", "NZDUSD", "USDCAD", "EURGBP", "EURJPY", "GBPJPY")

_SPECS: dict[str, ContractSpec] = {
    "XAUUSD": ContractSpec("XAUUSD", 100, "oz"),
    # Owner decision 2026-11-30.
    "XAGUSD": ContractSpec("XAGUSD", 5_000, "oz"),
    "BTCUSD": ContractSpec("BTCUSD", 1, "BTC"),
    "ETHUSD": ContractSpec("ETHUSD", 1, "ETH"),
    **{s: ContractSpec(s, 100_000, s[:3]) for s in _FX},
}


def _canonical(symbol: str) -> str:
    try:
        from utils.symbol import canonical

        return canonical(str(symbol).strip())
    except Exception:
        return str(symbol).strip().upper().replace("_", "").replace("/", "")


def contract_spec(symbol: str) -> ContractSpec:
    key = _canonical(symbol)
    try:
        return _SPECS[key]
    except KeyError:
        raise UnknownInstrumentError(
            f"no contract spec for {symbol!r} (spec {CONTRACT_SPEC_VERSION}); refusing to assume a lot size"
        ) from None


def units_per_lot(symbol: str) -> int:
    return contract_spec(symbol).units_per_lot


def units_to_lots(symbol: str, units: float) -> float:
    """Exact in decimal, then returned as float for the float callers."""
    return float(Decimal(repr(float(units))) / Decimal(units_per_lot(symbol)))


def lots_to_units(symbol: str, lots: float) -> float:
    return float(Decimal(repr(float(lots))) * Decimal(units_per_lot(symbol)))


def margin_required(symbol: str, units: float, price: float) -> float:
    """Paper initial margin for ``units`` at ``price``: |units| x price x rate."""
    spec = contract_spec(symbol)
    notional = abs(Decimal(repr(float(units)))) * Decimal(repr(float(price)))
    return float(notional * spec.paper_margin_rate)
