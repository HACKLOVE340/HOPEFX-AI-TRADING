"""Per-currency gross exposure limit for new FX entries.

Owner decision (2026-10-23): group FX pairs by base currency; a new entry may
not take a base-currency group above 40% of equity. Pattern from LEAN's sector
exposure model (Apache-2.0 reference; re-implemented, no code copied).

Rules, all fail-closed:

* An FX pair is six letters whose two legs are both ISO 4217 fiat currencies
  (for example ``EURUSD`` or ``EUR/USD``). Its base currency is the first three
  letters. Precious metals (XAU, XAG, XPT, XPD) and every other symbol have no
  currency group, so ``XAUUSD`` is not an FX pair for this rule.
* Gross exposure is the sum of ``|quantity| * price`` over open positions in a
  group. Longs and shorts in the same base currency add, so a hedge does not
  reduce the measured exposure. This is conservative on purpose.
* A position with no finite, positive price is unmeasured. Unmeasured exposure
  blocks the entry. Unmeasured is never counted as zero.
* A non-FX position has no group, so it is not counted against any limit. It
  is reported in the result so the operator can see it.
* Equity must be measured and positive, or the check refuses (for FX entries).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from numbers import Real
from typing import Any

#: Owner decision: maximum gross exposure per base currency, as a fraction of equity.
MAX_CURRENCY_EXPOSURE_PCT: float = 0.40

#: ISO 4217 active fiat currency codes. Fund and precious-metal codes are excluded on purpose.
FIAT_CURRENCIES: frozenset[str] = frozenset(
    [
        "AED",
        "AFN",
        "ALL",
        "AMD",
        "ANG",
        "AOA",
        "ARS",
        "AUD",
        "AWG",
        "AZN",
        "BAM",
        "BBD",
        "BDT",
        "BGN",
        "BHD",
        "BIF",
        "BMD",
        "BND",
        "BOB",
        "BRL",
        "BSD",
        "BTN",
        "BWP",
        "BYN",
        "BZD",
        "CAD",
        "CDF",
        "CHF",
        "CLP",
        "CNY",
        "COP",
        "CRC",
        "CUC",
        "CUP",
        "CVE",
        "CZK",
        "DJF",
        "DKK",
        "DOP",
        "DZD",
        "EGP",
        "ERN",
        "ETB",
        "EUR",
        "FJD",
        "FKP",
        "GBP",
        "GEL",
        "GHS",
        "GIP",
        "GMD",
        "GNF",
        "GTQ",
        "GYD",
        "HKD",
        "HNL",
        "HTG",
        "HUF",
        "IDR",
        "ILS",
        "INR",
        "IQD",
        "IRR",
        "ISK",
        "JMD",
        "JOD",
        "JPY",
        "KES",
        "KGS",
        "KHR",
        "KMF",
        "KPW",
        "KRW",
        "KWD",
        "KYD",
        "KZT",
        "LAK",
        "LBP",
        "LKR",
        "LRD",
        "LSL",
        "LYD",
        "MAD",
        "MDL",
        "MGA",
        "MKD",
        "MMK",
        "MNT",
        "MOP",
        "MRU",
        "MUR",
        "MVR",
        "MWK",
        "MXN",
        "MYR",
        "MZN",
        "NAD",
        "NGN",
        "NIO",
        "NOK",
        "NPR",
        "NZD",
        "OMR",
        "PAB",
        "PEN",
        "PGK",
        "PHP",
        "PKR",
        "PLN",
        "PYG",
        "QAR",
        "RON",
        "RSD",
        "RUB",
        "RWF",
        "SAR",
        "SBD",
        "SCR",
        "SDG",
        "SEK",
        "SGD",
        "SHP",
        "SLE",
        "SLL",
        "SOS",
        "SRD",
        "SSP",
        "STN",
        "SVC",
        "SYP",
        "SZL",
        "THB",
        "TJS",
        "TMT",
        "TND",
        "TOP",
        "TRY",
        "TTD",
        "TWD",
        "TZS",
        "UAH",
        "UGX",
        "USD",
        "UYU",
        "UZS",
        "VED",
        "VES",
        "VND",
        "VUV",
        "WST",
        "XAF",
        "XCD",
        "XOF",
        "XPF",
        "YER",
        "ZAR",
        "ZMW",
        "ZWL",
    ]
)


def base_currency(symbol: object) -> str | None:
    """The base currency of a six-letter fiat/fiat pair, or None for any other symbol."""
    if not isinstance(symbol, str):
        return None
    raw = symbol.strip().upper().replace("/", "").replace("_", "")
    if len(raw) != 6 or not raw.isalpha():
        return None
    base, quote = raw[:3], raw[3:]
    if base not in FIAT_CURRENCIES or quote not in FIAT_CURRENCIES:
        return None
    return base


def _finite_positive(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, Real):
        return None
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        return None
    return number


def _field(position: Any, name: str) -> Any:
    if isinstance(position, Mapping):
        return position.get(name)
    return getattr(position, name, None)


@dataclass(frozen=True)
class ExposureResult:
    allowed: bool
    reason_code: str | None
    detail: str
    group: str | None = None
    group_exposure: float | None = None
    limit: float | None = None
    unmeasured: tuple[str, ...] = field(default_factory=tuple)
    non_fx: tuple[str, ...] = field(default_factory=tuple)


def gross_exposure_by_base(positions: Iterable[Any]) -> tuple[dict[str, float], list[str], list[str]]:
    """Return (exposure per base currency, unmeasured position ids, non-FX position ids)."""
    totals: dict[str, float] = {}
    unmeasured: list[str] = []
    non_fx: list[str] = []
    for position in positions:
        ident = str(_field(position, "id") or _field(position, "symbol") or "?")
        group = base_currency(_field(position, "symbol"))
        if group is None:
            non_fx.append(ident)
            continue
        raw_quantity = _field(position, "quantity")
        if isinstance(raw_quantity, Real) and not isinstance(raw_quantity, bool):
            raw_quantity = abs(raw_quantity)
        quantity = _finite_positive(raw_quantity)
        price = _finite_positive(_field(position, "current_price"))
        if quantity is None or price is None:
            unmeasured.append(ident)
            continue
        totals[group] = totals.get(group, 0.0) + quantity * price
    return totals, unmeasured, non_fx


def check_new_entry(
    *,
    symbol: object,
    quantity: float,
    price: float | None,
    equity: float | None,
    positions: Iterable[Any],
    limit_pct: float = MAX_CURRENCY_EXPOSURE_PCT,
) -> ExposureResult:
    """Decide whether a new entry in `symbol` keeps its currency group under the limit."""
    totals, unmeasured, non_fx = gross_exposure_by_base(positions)
    group = base_currency(symbol)
    if group is None:
        # Not an FX pair: no group and no limit. Existing positions are still reported.
        return ExposureResult(
            True, None, "symbol has no currency group; not limited", None, None, None, (), tuple(non_fx)
        )

    if unmeasured:
        return ExposureResult(
            False,
            "EXPOSURE_UNMEASURED",
            f"{len(unmeasured)} open position(s) have no finite price; currency exposure is unknown",
            group,
            None,
            None,
            tuple(unmeasured),
            tuple(non_fx),
        )

    eq = _finite_positive(equity)
    if eq is None:
        return ExposureResult(
            False, "EQUITY_UNMEASURED", "equity is not measured; currency exposure cannot be checked", group
        )

    qty = _finite_positive(quantity)
    px = _finite_positive(price)
    if qty is None or px is None:
        return ExposureResult(
            False,
            "EXPOSURE_UNMEASURED",
            "the order has no finite price, so its exposure cannot be measured",
            group,
        )

    limit = eq * limit_pct
    current = totals.get(group, 0.0)
    projected = current + qty * px
    if projected > limit:
        return ExposureResult(
            False,
            "CURRENCY_EXPOSURE",
            f"{group} gross exposure would be {projected:.2f}, above {limit_pct:.0%} of equity ({limit:.2f})",
            group,
            projected,
            limit,
            tuple(unmeasured),
            tuple(non_fx),
        )
    return ExposureResult(
        True,
        None,
        f"{group} gross exposure {projected:.2f} within limit {limit:.2f}",
        group,
        projected,
        limit,
        (),
        tuple(non_fx),
    )
