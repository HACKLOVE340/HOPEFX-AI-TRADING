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
    "PublishedFigure",
    "UnknownInstrumentError",
    "contract_spec",
    "lots_to_units",
    "margin_required",
    "units_per_lot",
    "units_to_lots",
]

CONTRACT_SPEC_VERSION = "2026-12-07.1"  # XAUUSD paper margin = OANDA's published 5.00% (§A33.4)


class UnknownInstrumentError(KeyError):
    """The contract spec has no row for this instrument; nothing is assumed."""


@dataclass(frozen=True)
class PublishedFigure:
    """Where a rate in this spec came from: a page, the day it was read, its exact words."""

    url: str
    retrieved: str  # ISO date the page was fetched
    quote: str  # the page's own words for the figure, verbatim
    publisher: str


@dataclass(frozen=True)
class ContractSpec:
    symbol: str
    units_per_lot: int
    unit: str  # what one quantity unit is: "oz" or the FX base currency
    #: Initial margin as a fraction of notional for the PAPER account. 0.02 is
    #: the platform's earlier paper basis (it was a flat constant in
    #: api/trading.py); it is per instrument so each can be set from a source.
    paper_margin_rate: Decimal = Decimal("0.02")
    #: True while paper_margin_rate is the 0.02 placeholder and not a rate taken
    #: from a published source (owner decision 2026-11-30).
    margin_rate_is_placeholder: bool = True
    #: The source of a non-placeholder rate. None while the rate is a placeholder.
    margin_rate_source: PublishedFigure | None = None


#: Owner decision 2026-12-07 (MASTER_OUTSTANDING §A33.4): XAUUSD takes OANDA's
#: published retail gold margin. Read from OANDA (Europe) Limited's UK page, whose
#: retail table the FCA governs. That page was the only OANDA page fetched that day
#: whose server-rendered text stated a gold figure. The US, EU, AU, SG and CA pages
#: render their tables in the browser and stated none, so this is the UK figure,
#: not a comparison across jurisdictions. Commission is NOT taken from OANDA: no
#: page fetched that day states one for gold CFDs. The metals page says spreads
#: "start from just 19 cents per troy ounce" and gives "zero commission" only for
#: spread betting. The paper gold fee stays the owner's 2026-11-30 $3.50 per lot.
_OANDA_GOLD_MARGIN = PublishedFigure(
    url="https://www.oanda.com/uk-en/trading/spreads-margin/",
    retrieved="2026-12-07",
    quote="Non-major forex & gold 20:1 5.00%",
    publisher="OANDA (Europe) Limited, retail clients, margin governed by the FCA",
)


_FX = ("EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD", "NZDUSD", "USDCAD", "EURGBP", "EURJPY", "GBPJPY")

_SPECS: dict[str, ContractSpec] = {
    "XAUUSD": ContractSpec(
        "XAUUSD",
        100,
        "oz",
        paper_margin_rate=Decimal("0.05"),
        margin_rate_is_placeholder=False,
        margin_rate_source=_OANDA_GOLD_MARGIN,
    ),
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
