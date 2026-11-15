# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Deterministic information extraction for financial news text (domain 15).

Standard library only, no model, no network, no wall clock. The same text and
the same ``reference_time`` always give the same result.

What comes out is *structured data with provenance*: every extraction carries
the id of the rule that matched, a confidence, and the character span of the
text that justifies it (``text[evidence.start:evidence.end] == evidence.text``).
Text no rule matches yields nothing; there is no fallback guess. Where a phrase
is ambiguous ("gold" the colour, "Fed up", "next Friday") the rule either
declines or says so in a lower confidence.

NOT WIRED INTO TRADING. Nothing here imports the order path, the risk gate or a
signal engine, and nothing here returns a direction. A data-release surprise is
the *numeric* sign of ``actual - forecast``; whether that is good for gold
depends on the indicator (a higher unemployment rate is not "bullish") and is
deliberately left to a caller that has been reviewed to decide it.

Types: ``DataRelease.event_type`` uses the string values of
``news.economic_calendar.EventType`` ("inflation", "employment", "gdp", "pmi",
"retail_sales", "central_bank"). That package pulls in network dependencies, so
the values are mirrored here as strings instead of imported; a unit test pins
them to the enum when it is importable.

Confidence is a rule-level constant, not a probability: it ranks how much a
rule can be trusted, it is not calibrated.
"""

from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

__all__ = [
    "DataRelease",
    "Entity",
    "Evidence",
    "Extraction",
    "ExtractionResult",
    "FieldValue",
    "Quantity",
    "RateDecision",
    "Surprise",
    "TimeRef",
    "extract",
    "to_dict",
]


# --------------------------------------------------------------------------- types


@dataclass(frozen=True)
class Evidence:
    """Where in the source text an extraction came from."""

    start: int
    end: int
    text: str


@dataclass(frozen=True)
class Extraction:
    rule_id: str
    confidence: float
    evidence: Evidence


@dataclass(frozen=True)
class Entity(Extraction):
    kind: str  # central_bank | instrument | currency | indicator | role
    canonical: str
    note: str = ""


@dataclass(frozen=True)
class Quantity(Extraction):
    kind: str  # percent | basis_points | price | amount | range
    value: Decimal | None  # None for a range
    unit: str  # percent | bp | USD | EUR | GBP | JPY | CHF
    low: Decimal | None = None
    high: Decimal | None = None
    per: str | None = None  # "ounce", "barrel" for "$2,350 an ounce"


@dataclass(frozen=True)
class TimeRef(Extraction):
    kind: str  # date | datetime | time_of_day
    granularity: str  # day | week | hour | minute
    resolved: date | datetime | None  # None for a bare time of day
    utc_offset_minutes: int | None = None
    clock: str | None = None  # "08:30" for time_of_day


@dataclass(frozen=True)
class FieldValue(Extraction):
    name: str
    value: Any
    unit: str | None = None


@dataclass(frozen=True)
class RateDecision(Extraction):
    central_bank: FieldValue = None  # type: ignore[assignment]
    action: FieldValue = None  # type: ignore[assignment]  # hike | cut | hold
    size_bp: FieldValue | None = None
    level_pct: FieldValue | None = None
    target_range_pct: FieldValue | None = None  # value is (low, high)
    event_type: str = "central_bank"


@dataclass(frozen=True)
class Surprise(Extraction):
    sign: int = 0  # sign of actual - forecast: +1, 0, -1
    magnitude: Decimal = Decimal(0)
    unit: str = ""


@dataclass(frozen=True)
class DataRelease(Extraction):
    indicator: FieldValue = None  # type: ignore[assignment]
    event_type: str = "other"
    actual: FieldValue = None  # type: ignore[assignment]
    forecast: FieldValue | None = None
    previous: FieldValue | None = None
    surprise: Surprise | None = None


@dataclass(frozen=True)
class ExtractionResult:
    text: str
    reference_time: datetime
    entities: tuple[Entity, ...]
    quantities: tuple[Quantity, ...]
    times: tuple[TimeRef, ...]
    events: tuple[RateDecision | DataRelease, ...]


def to_dict(obj: Any) -> Any:
    """JSON-friendly plain structure (Decimal and datetimes become strings)."""
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        out = {f.name: to_dict(getattr(obj, f.name)) for f in dataclasses.fields(obj)}
        out["type"] = type(obj).__name__
        return out
    if isinstance(obj, (list, tuple)):
        return [to_dict(x) for x in obj]
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    return obj


# ------------------------------------------------------------------------ helpers

_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_FLAGS = re.IGNORECASE


def _ev(text: str, start: int, end: int) -> Evidence:
    return Evidence(start, end, text[start:end])


def _dec(raw: str) -> Decimal:
    try:
        return Decimal(raw.replace(",", ""))
    except InvalidOperation:  # pragma: no cover - the regex only passes numerics
        raise ValueError(raw) from None


_SENT_SPLIT = re.compile(r"(?<!\b[A-Z]\.)(?<=[.!?])\s+(?=[A-Z\"'(])|[;\n]+")


def _sentences(text: str) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    pos = 0
    for m in _SENT_SPLIT.finditer(text):
        if m.start() > pos and text[pos : m.start()].strip():
            out.append((pos, m.start()))
        pos = m.end()
    if pos < len(text) and text[pos:].strip():
        out.append((pos, len(text)))
    return out


def _sentence_of(sents: list[tuple[int, int]], pos: int) -> tuple[int, int]:
    for s, e in sents:
        if s <= pos < e or pos == e:
            return s, e
    return 0, 0


# ---------------------------------------------------------------------- entities

_BANKS: tuple[tuple[str, str, str, float], ...] = (
    # rule id, canonical, pattern (case-sensitive acronyms), confidence
    ("ENT-CB-FED-ACRONYM", "FED", r"\b(?:Fed|FED)\b(?![-])", 0.9),
    ("ENT-CB-FED-NAME", "FED", r"\bFederal Reserve\b(?!\s+Bank\b)", 0.97),
    ("ENT-CB-FED-FOMC", "FED", r"\b(?:FOMC|Federal Open Market Committee)\b", 0.97),
    ("ENT-CB-ECB", "ECB", r"\b(?:ECB|European Central Bank)\b", 0.97),
    ("ENT-CB-BOE", "BOE", r"\b(?:BoE|BOE|Bank of England)\b", 0.95),
    ("ENT-CB-BOJ", "BOJ", r"\b(?:BoJ|BOJ|Bank of Japan)\b", 0.95),
    ("ENT-CB-PBOC", "PBOC", r"\b(?:PBoC|PBOC|People[’']s Bank of China)\b", 0.97),
    ("ENT-CB-SNB", "SNB", r"\b(?:SNB|Swiss National Bank)\b", 0.95),
    ("ENT-CB-RBA", "RBA", r"\b(?:RBA|Reserve Bank of Australia)\b", 0.95),
    ("ENT-CB-BOC", "BOC", r"\b(?:BoC|Bank of Canada)\b", 0.95),
    ("ENT-CB-RBNZ", "RBNZ", r"\b(?:RBNZ|Reserve Bank of New Zealand)\b", 0.97),
)
_BANK_ALT = "|".join(p for _, _, p, _ in _BANKS).replace("(?![-])", "")
_FED_UP = re.compile(r"\s+up\b", _FLAGS)

_ROLE_WORDS = (
    ("DEPUTY_GOVERNOR", r"Deputy\s+Governor"),
    ("VICE_CHAIR", r"Vice\s+Chair(?:man|woman|person)?"),
    ("CHAIR", r"Chair(?:man|woman|person)?"),
    ("GOVERNOR", r"Governor"),
    ("PRESIDENT", r"President"),
)
_ROLE = re.compile(
    rf"(?P<bank>{_BANK_ALT})(?:[’']s)?\s+(?i:(?P<role>"
    + "|".join(f"(?P<r{i}>{p})" for i, (_, p) in enumerate(_ROLE_WORDS))
    + r"))\b"
)
_TREASURY_ROLE = re.compile(r"\b(?:US |U\.S\. )?Treasury Secretary\b")

_INDICATOR_RES: list[tuple[str, str, str, re.Pattern[str]]] = []


def _ind(rule: str, canon: str, etype: str, *patterns: tuple[str, bool]) -> None:
    # (pattern, case_insensitive): acronyms stay case-sensitive, spelled-out forms do not.
    for pat, ci in patterns:
        _INDICATOR_RES.append((rule, canon, etype, re.compile(pat, _FLAGS if ci else 0)))


_ind("ENT-IND-CPI", "CPI", "inflation", (r"\bCPI\b", False), (r"\bconsumer price index\b", True))
_ind(
    "ENT-IND-PCE",
    "PCE",
    "inflation",
    (r"\bPCE\b", False),
    (r"\bpersonal consumption expenditures?\b", True),
)
_ind("ENT-IND-NFP", "NFP", "employment", (r"\bNFP\b", False), (r"\bnon-?farm payrolls?\b", True))
_ind("ENT-IND-GDP", "GDP", "gdp", (r"\bGDP\b", False), (r"\bgross domestic product\b", True))
_ind(
    "ENT-IND-PMI",
    "PMI",
    "pmi",
    (r"(?:\b(?:S&P Global|ISM|Caixin|Markit)\s+)?(?:\b(?:manufacturing|services|composite)\s+)?\bPMI\b", False),
)
_ind("ENT-IND-UNEMPLOYMENT", "UNEMPLOYMENT_RATE", "employment", (r"\b(?:unemployment|jobless) rate\b", True))
_ind(
    "ENT-IND-JOBLESS-CLAIMS",
    "JOBLESS_CLAIMS",
    "employment",
    (r"\b(?:initial |continuing )?jobless claims\b", True),
)
_ind("ENT-IND-RETAIL-SALES", "RETAIL_SALES", "retail_sales", (r"\bretail sales\b", True))

_PAIR_CODES = "USD|EUR|GBP|JPY|CHF|CAD|AUD|NZD"
_PAIR = re.compile(rf"\b(?P<b>XAU|XAG|{_PAIR_CODES})/?(?P<q>{_PAIR_CODES})\b")
_CURRENCY_CODE = re.compile(rf"\b(?:{_PAIR_CODES}|CNY|CNH)\b")
_CURRENCY_WORDS = (
    ("euro", "EUR"),
    ("yen", "JPY"),
    ("sterling", "GBP"),
    ("Swiss franc", "CHF"),
    ("yuan", "CNY"),
    ("greenback", "USD"),
)
_OTHER_INSTRUMENTS: tuple[tuple[str, str, str, int, float], ...] = (
    ("ENT-INSTR-DXY", "DXY", r"\bDXY\b|\bdollar index\b", 0, 0.95),
    ("ENT-INSTR-US10Y", "US10Y", r"\bUS10Y\b|\b10-year (?:US )?(?:Treasury )?yields?\b|\b10-year Treasury\b", 0, 0.95),
)

# "gold" is only an instrument when the sentence is about markets, and never
# when it is plainly the colour, the medal or the metal-as-jewellery.
_GOLD = re.compile(r"\bgold\b", _FLAGS)
_GOLD_NOT_AFTER = re.compile(
    r"[- ]?(?:medal\w*|plated|colou?red|coloured|ring|chain|leaf|standard|card|digger|fish|finch|star|tooth|"
    r"watch|bracelet|paint|trim|dress|jewel\w*|necklace|coast|cup|glove\w*|haired|brown|yellow)\b",
    _FLAGS,
)
_GOLD_NOT_BEFORE = re.compile(r"\b(?:rose|white|solid|pure|old|antique|liquid|black|olympic|win\w*|won)\s+$", _FLAGS)
_GOLD_NOT_SENTENCE = re.compile(r"\b(?:medal\w*|olympi\w*|podium|trophy|champion\w*|jewel\w*)\b", _FLAGS)
_GOLD_MARKET = re.compile(
    r"\b(?:ounce|oz|bullion|futures|spot|XAU\w*|prices?|rall(?:y|ies|ied)|safe[- ]haven|haven|ETFs?|yields?|"
    r"dollar|traders?|bullish|bearish|slump\w*|surg\w*|tumbl\w*|gains?|slides?|slips?|climbs?|jumps?|"
    r"drops?|falls?|rises?|record|per ounce|CPI|NFP|Fed|FOMC|rates?|inflation|DXY)\b|\$|\d\s?%",
    _FLAGS,
)


def _extract_entities(text: str, sents: list[tuple[int, int]]) -> list[Entity]:
    out: list[Entity] = []

    roles: list[tuple[int, int]] = []
    for m in _ROLE.finditer(text):
        bank = next(c for r, c, p, _ in _BANKS if re.fullmatch(p, m.group("bank")))
        role = next(name for i, (name, _) in enumerate(_ROLE_WORDS) if m.group(f"r{i}"))
        out.append(Entity("ENT-ROLE", 0.9, _ev(text, m.start(), m.end()), "role", f"{bank}:{role}"))
        roles.append(m.span())
    for m in _TREASURY_ROLE.finditer(text):
        out.append(Entity("ENT-ROLE-TREASURY", 0.9, _ev(text, m.start(), m.end()), "role", "US_TREASURY:SECRETARY"))

    for rule, canon, pat, conf in _BANKS:
        for m in re.finditer(pat, text):
            if canon == "FED" and rule == "ENT-CB-FED-ACRONYM" and _FED_UP.match(text, m.end()):
                continue  # "Fed up": an adjective, not the central bank
            out.append(Entity(rule, conf, _ev(text, m.start(), m.end()), "central_bank", canon))

    for rule, canon, etype, rx in _INDICATOR_RES:
        for m in rx.finditer(text):
            out.append(Entity(rule, 0.95, _ev(text, m.start(), m.end()), "indicator", canon, etype))

    for m in _PAIR.finditer(text):
        if m.group("b") == m.group("q"):
            continue
        out.append(
            Entity("ENT-INSTR-PAIR", 0.95, _ev(text, m.start(), m.end()), "instrument", m.group("b") + m.group("q"))
        )
    for rule, canon, pat, flags, conf in _OTHER_INSTRUMENTS:
        for m in re.finditer(pat, text, flags | _FLAGS if canon != "DXY" else flags):
            out.append(Entity(rule, conf, _ev(text, m.start(), m.end()), "instrument", canon))

    for m in _CURRENCY_CODE.finditer(text):
        out.append(Entity("ENT-CCY-CODE", 0.9, _ev(text, m.start(), m.end()), "currency", m.group(0)))
    for word, code in _CURRENCY_WORDS:
        for m in re.finditer(rf"\b{word}\b", text, _FLAGS):
            out.append(Entity("ENT-CCY-WORD", 0.8, _ev(text, m.start(), m.end()), "currency", code))

    for m in _GOLD.finditer(text):
        s, e = _sentence_of(sents, m.start())
        sentence = text[s:e]
        if _GOLD_NOT_AFTER.match(text, m.end()) or _GOLD_NOT_BEFORE.search(text[max(s, m.start() - 20) : m.start()]):
            continue
        if _GOLD_NOT_SENTENCE.search(sentence):
            continue
        ctx = _GOLD_MARKET.search(sentence)
        if ctx is None:
            continue  # no market context: could be anything, so say nothing
        strong = bool(re.search(r"\b(?:ounce|oz|bullion|XAU\w*|spot|safe[- ]haven)\b", sentence, _FLAGS))
        out.append(
            Entity(
                "ENT-INSTR-GOLD-CONTEXT",
                0.9 if strong else 0.75,
                _ev(text, m.start(), m.end()),
                "instrument",
                "XAU",
                f"market context: {ctx.group(0)!r}",
            )
        )

    # A span wholly inside a longer span of another kind is part of it
    # ("EUR/USD" is a pair, not two currencies) -- except inside a role, where
    # the bank is kept so callers can still see it.
    kept: list[Entity] = []
    for ent in out:
        s, e = ent.evidence.start, ent.evidence.end
        contained = any(
            o is not ent
            and o.kind != "role"
            and o.kind != ent.kind
            and o.evidence.start <= s
            and e <= o.evidence.end
            and (o.evidence.end - o.evidence.start) > (e - s)
            for o in out
        )
        dup = any(
            o is not ent
            and o.kind == ent.kind
            and (o.evidence.start, o.evidence.end) == (s, e)
            and (o.confidence, o.rule_id) > (ent.confidence, ent.rule_id)
            for o in out
        )
        if not contained and not dup:
            kept.append(ent)
    kept.sort(key=lambda x: (x.evidence.start, x.evidence.end, x.rule_id))
    return kept


# -------------------------------------------------------------------- quantities

_UNIT_PCT = r"%|percent|per\s?cent|pct"
_UNIT_BP = r"bps?|basis[\s-]points?|bips"
_CCY_SYM = {"$": "USD", "US$": "USD", "€": "EUR", "£": "GBP"}
_MAG = {
    "k": Decimal(10) ** 3,
    "thousand": Decimal(10) ** 3,
    "m": Decimal(10) ** 6,
    "mn": Decimal(10) ** 6,
    "million": Decimal(10) ** 6,
    "b": Decimal(10) ** 9,
    "bn": Decimal(10) ** 9,
    "billion": Decimal(10) ** 9,
    "tn": Decimal(10) ** 12,
    "trillion": Decimal(10) ** 12,
}

_RANGE = re.compile(
    rf"(?<![\w.%])(?P<c1>US\$|[$€£])?(?P<a>{_NUM})\s?(?P<u1>{_UNIT_PCT}|{_UNIT_BP})?"
    rf"(?:\s?[-–—]\s?|\s+to\s+)(?P<c2>US\$|[$€£])?(?P<b>{_NUM})\s?(?P<u2>{_UNIT_PCT}|{_UNIT_BP})?(?![\w.]*\w)",
    _FLAGS,
)
_PCT = re.compile(rf"(?<![\w.%])(?P<sign>[+\-−])?(?P<n>{_NUM})\s?(?:{_UNIT_PCT})(?!\w)", _FLAGS)
_BP = re.compile(rf"(?<![\w.%])(?P<n>{_NUM})\s?-?(?:{_UNIT_BP})(?!\w)", _FLAGS)
_BP_WORD = re.compile(r"\b(?P<w>quarter|half)[\s-]point\b", _FLAGS)
_PRICE_SYM = re.compile(
    rf"(?P<c>US\$|[$€£])\s?(?P<n>{_NUM})(?:\s?(?P<m>billion|million|thousand|trillion|bn|mn|tn|[kmb])(?![a-z]))?"
    r"(?:\s*(?:an?|per|/)\s*(?P<per>ounce|oz|barrel|bbl)\b)?",
    _FLAGS,
)
_PRICE_CODE = re.compile(rf"(?<![\w.])(?P<n>{_NUM})\s?(?P<c>USD|EUR|GBP|JPY|CHF)\b")


def _range_unit(u: str | None) -> str | None:
    if u is None:
        return None
    return "percent" if re.fullmatch(_UNIT_PCT, u, _FLAGS) else "bp"


def _extract_quantities(text: str) -> list[Quantity]:
    ranges: list[Quantity] = []
    pos = 0
    while True:
        m = _RANGE.search(text, pos)
        if m is None:
            break
        u1, u2 = _range_unit(m.group("u1")), _range_unit(m.group("u2"))
        unit = u2 or u1
        ccy = _CCY_SYM.get(m.group("c1") or m.group("c2") or "")
        # "by 0.25% to 4.35%" is a size then a level, and "from 5.5% to 5.25%" is a move, not a range
        joined_by_to = re.search(r"\bto\b", text[m.end("a") : m.start("b")], _FLAGS) is not None
        lead = re.search(r"\b(by|from)\s+(?:US\$|[$€£])?$", text[max(0, m.start() - 8) : m.start("a")], _FLAGS)
        if (
            (u1 and u2 and u1 != u2)
            or (unit is None and ccy is None)
            or (unit is not None and ccy is not None)
            or (joined_by_to and lead)
        ):
            # "25bp to 4.25%", "12-14", "2024-05": not one range; retry from the second number
            pos = m.start("b") if ((u1 and u2 and u1 != u2) or (joined_by_to and lead)) else m.end("a")
            continue
        pos = m.end()
        a, b = _dec(m.group("a")), _dec(m.group("b"))
        ranges.append(
            Quantity(
                "QTY-RANGE", 0.9, _ev(text, m.start(), m.end()), "range", None, unit or ccy or "", min(a, b), max(a, b)
            )
        )
    spans = [(q.evidence.start, q.evidence.end) for q in ranges]

    def free(s: int, e: int) -> bool:
        return not any(s < re_ and rs < e for rs, re_ in spans)

    singles: list[Quantity] = []
    for m in _PCT.finditer(text):
        if free(m.start(), m.end()):
            val = _dec(m.group("n"))
            if m.group("sign") in {"-", "−"}:
                val = -val
            singles.append(Quantity("QTY-PCT", 0.95, _ev(text, m.start(), m.end()), "percent", val, "percent"))
    for m in _BP.finditer(text):
        if free(m.start(), m.end()):
            singles.append(
                Quantity("QTY-BP", 0.95, _ev(text, m.start(), m.end()), "basis_points", _dec(m.group("n")), "bp")
            )
    for m in _BP_WORD.finditer(text):
        if free(m.start(), m.end()):
            bp = Decimal(25 if m.group("w").lower() == "quarter" else 50)
            singles.append(Quantity("QTY-BP-WORD", 0.8, _ev(text, m.start(), m.end()), "basis_points", bp, "bp"))
    for m in _PRICE_SYM.finditer(text):
        if free(m.start(), m.end()):
            val = _dec(m.group("n"))
            mag = m.group("m")
            kind = "price"
            if mag:
                val *= _MAG[mag.lower()]
                kind = "amount"
            sym = m.group("c")
            conf = 0.95 if sym == "US$" or sym in {"€", "£"} else 0.85  # bare "$" can be CAD/AUD
            singles.append(
                Quantity(
                    "QTY-PRICE-SYMBOL",
                    conf,
                    _ev(text, m.start(), m.end()),
                    kind,
                    val,
                    _CCY_SYM[sym],
                    per=("ounce" if (m.group("per") or "").lower() in {"ounce", "oz"} else m.group("per")),
                )
            )
    for m in _PRICE_CODE.finditer(text):
        if free(m.start(), m.end()):
            singles.append(
                Quantity(
                    "QTY-PRICE-CODE", 0.9, _ev(text, m.start(), m.end()), "price", _dec(m.group("n")), m.group("c")
                )
            )
    out = ranges + singles
    out.sort(key=lambda q: (q.evidence.start, q.evidence.end, q.rule_id))
    return out


# --------------------------------------------------------------------- date/time

_MONTHS = {
    m: i
    for i, names in enumerate(
        [
            ("Jan", "January"),
            ("Feb", "February"),
            ("Mar", "March"),
            ("Apr", "April"),
            ("May",),
            ("Jun", "June"),
            ("Jul", "July"),
            ("Aug", "August"),
            ("Sep", "Sept", "September"),
            ("Oct", "October"),
            ("Nov", "November"),
            ("Dec", "December"),
        ],
        start=1,
    )
    for m in names
}
_MON = "|".join(sorted(_MONTHS, key=len, reverse=True))
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_WORD_NUM = {
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}
_N = r"\d+|" + "|".join(_WORD_NUM)
_TZ_OFFSETS = {"UTC": 0, "GMT": 0, "Z": 0, "EST": -300, "EDT": -240, "CET": 60, "CEST": 120, "JST": 540}

_T_ISO = re.compile(r"(?<![\w-])(\d{4})-(\d{2})-(\d{2})(?![\w-])")
_T_MD = re.compile(rf"\b(?P<mon>{_MON})\.?\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(?P<y>\d{{4}}))?\b(?!\s?%)")
_T_DM = re.compile(rf"\b(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<mon>{_MON})\b\.?(?:,?\s+(?P<y>\d{{4}}))?\b")
_T_REL_WORD = re.compile(r"\b(today|tomorrow|yesterday)\b", _FLAGS)
_T_WEEKDAY = re.compile(rf"\b(next|this|last)\s+({'|'.join(_WEEKDAYS)})\b", _FLAGS)
_T_IN = re.compile(rf"\bin\s+(?P<n>{_N})\s+(?P<u>minute|hour|day|week)s?\b", _FLAGS)
_T_AGO = re.compile(rf"\b(?P<n>{_N})\s+(?P<u>minute|hour|day|week)s?\s+ago\b", _FLAGS)
_T_CLOCK = re.compile(r"\b(?P<h>[01]?\d|2[0-3]):(?P<m>[0-5]\d)\s?(?P<tz>UTC|GMT|EST|EDT|CET|CEST|JST|Z)\b")


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _extract_times(text: str, ref: datetime, sents: list[tuple[int, int]]) -> list[TimeRef]:
    out: list[TimeRef] = []
    today = ref.date()

    def add(rule: str, conf: float, m: re.Match[str], kind: str, gran: str, resolved: Any, **kw: Any) -> None:
        out.append(TimeRef(rule, conf, _ev(text, m.start(), m.end()), kind, gran, resolved, **kw))

    for m in _T_ISO.finditer(text):
        d = _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if d:
            add("TIME-ISO-DATE", 0.99, m, "date", "day", d)
    for rx in (_T_MD, _T_DM):
        for m in rx.finditer(text):
            mon = _MONTHS[m.group("mon")]
            day = int(m.group("d"))
            if m.group("y"):
                d = _safe_date(int(m.group("y")), mon, day)
                rule, conf = "TIME-DATE-YEAR", 0.97
            else:
                # no year: the next occurrence on or after the reference date
                d = _safe_date(today.year, mon, day)
                if d and d < today:
                    d = _safe_date(today.year + 1, mon, day)
                rule, conf = "TIME-DATE-NOYEAR", 0.6
            if d:
                add(rule, conf, m, "date", "day", d)
    for m in _T_REL_WORD.finditer(text):
        offset = {"today": 0, "tomorrow": 1, "yesterday": -1}[m.group(1).lower()]
        add("TIME-RELATIVE-DAY", 0.95, m, "date", "day", today + timedelta(days=offset))
    for m in _T_WEEKDAY.finditer(text):
        target = _WEEKDAYS.index(m.group(2).lower())
        delta = (target - today.weekday()) % 7
        which = m.group(1).lower()
        if which == "this":  # on or after the reference date
            d = today + timedelta(days=delta)
        elif which == "next":  # first one strictly after the reference date
            d = today + timedelta(days=delta or 7)
        else:  # last: most recent strictly before the reference date
            d = today - timedelta(days=(today.weekday() - target) % 7 or 7)
        add("TIME-WEEKDAY", 0.6, m, "date", "day", d)
    for rx, sign, rule in ((_T_IN, 1, "TIME-IN-DURATION"), (_T_AGO, -1, "TIME-AGO-DURATION")):
        for m in rx.finditer(text):
            n_raw = m.group("n").lower()
            n = int(n_raw) if n_raw.isdigit() else _WORD_NUM[n_raw]
            unit = m.group("u").lower()
            if unit in {"minute", "hour"}:
                dur: timedelta = timedelta(minutes=n) if unit == "minute" else timedelta(hours=n)
                add(rule, 0.9, m, "datetime", unit, ref + sign * dur)
            else:
                days = n * (7 if unit == "week" else 1)
                add(rule, 0.9, m, "date", "week" if unit == "week" else "day", today + sign * timedelta(days=days))
    for m in _T_CLOCK.finditer(text):
        add(
            "TIME-CLOCK",
            0.9,
            m,
            "time_of_day",
            "minute",
            None,
            utc_offset_minutes=_TZ_OFFSETS[m.group("tz")],
            clock=f"{int(m.group('h')):02d}:{m.group('m')}",
        )

    # A date and a clock time in the same sentence combine into one datetime,
    # only when it is unambiguous (exactly one of each).
    for s, e in sents:
        dates = [t for t in out if t.kind == "date" and s <= t.evidence.start < e]
        clocks = [t for t in out if t.kind == "time_of_day" and s <= t.evidence.start < e]
        if len(dates) == 1 and len(clocks) == 1:
            dt, clk = dates[0], clocks[0]
            hh, mm = (int(x) for x in (clk.clock or "00:00").split(":"))
            tz = timezone(timedelta(minutes=clk.utc_offset_minutes or 0))
            lo = min(dt.evidence.start, clk.evidence.start)
            hi = max(dt.evidence.end, clk.evidence.end)
            out.append(
                TimeRef(
                    "TIME-DATE-CLOCK",
                    round(min(dt.confidence, clk.confidence), 2),
                    _ev(text, lo, hi),
                    "datetime",
                    "minute",
                    datetime(dt.resolved.year, dt.resolved.month, dt.resolved.day, hh, mm, tzinfo=tz),  # type: ignore[union-attr]
                    utc_offset_minutes=clk.utc_offset_minutes,
                )
            )
    out.sort(key=lambda t: (t.evidence.start, t.evidence.end, t.rule_id))
    return out


# ------------------------------------------------------------------------ events

_MODS = (
    r"(?:(?:its|the|key|benchmark|main|interest|policy|official|base|bank|lending|borrowing|short-term|overnight|"
    r"refinancing|deposit|facility|repo|cash|federal|funds|target|a|another)\s+){0,4}"
)
_RATE = rf"{_MODS}rates?\b"
_MAX_BANK_GAP = 80  # characters between the central bank and its verb
_HEDGE = re.compile(
    r"(?<!as )\b(?:could|may|might|would|should|expected|expects?|likely|odds|bets?|sees?|signals?|hints?|"
    r"considers?|considering|debat\w+|weigh\w*|ponder\w*|speculat\w+|if|whether|poised|set to|ready to|prepar\w+|"
    r"plans?|will|eyes?|mull\w*|urges?|calls? for|pricing in|priced in)\b",
    _FLAGS,
)
_NEGATION = re.compile(r"\b(?:not|never|no|without|refuses?|refused|unlikely)\b|n[’']t\b", _FLAGS)
_HIKE_V = r"(?:rais(?:es|ed|e|ing)|hik(?:es|ed|e|ing)|lift(?:s|ed|ing)?|increas(?:es|ed|e)|boost(?:s|ed)?)"
_CUT_V = (
    r"(?:cut(?:s|ting)?|lower(?:s|ed|ing)?|slash(?:es|ed|ing)?|reduc(?:es|ed|e|ing)|trim(?:s|med)?|eas(?:es|ed|e|ing))"
)
_HOLD_V = r"(?:hold(?:s|ing)?|held|keep(?:s|ing)?|kept|leav(?:es|e|ing)|left|maintain(?:s|ed|ing)?|retain(?:s|ed)?)"
_NOUN_V = r"(?:deliver(?:s|ed)?|announc(?:es|ed)|approv(?:es|ed)|enact(?:s|ed)|implement(?:s|ed)|orders?)"
_RATE_ACTIONS: tuple[tuple[str, str, float, re.Pattern[str]], ...] = (
    ("EVT-RATE-HIKE-VERB", "hike", 0.9, re.compile(rf"\b{_HIKE_V}\s+{_RATE}", _FLAGS)),
    ("EVT-RATE-CUT-VERB", "cut", 0.9, re.compile(rf"\b{_CUT_V}\s+{_RATE}", _FLAGS)),
    ("EVT-RATE-HOLD-VERB", "hold", 0.9, re.compile(rf"\b{_HOLD_V}\s+{_RATE}", _FLAGS)),
    (
        "EVT-RATE-HOLD-NOCHANGE",
        "hold",
        0.9,
        re.compile(rf"\b(?:makes?|made)\s+no\s+change\s+(?:to|in)\s+{_RATE}", _FLAGS),
    ),
    ("EVT-RATE-HOLD-STEADY", "hold", 0.7, re.compile(r"\bholds?\s+(?:rates?\s+)?steady\b", _FLAGS)),
    (
        "EVT-RATE-HIKE-NOUN",
        "hike",
        0.85,
        re.compile(rf"\b{_NOUN_V}\s+(?:[\w.%-]+\s+){{0,4}}?rate\s+hike\b", _FLAGS),
    ),
    (
        "EVT-RATE-CUT-NOUN",
        "cut",
        0.85,
        re.compile(rf"\b{_NOUN_V}\s+(?:[\w.%-]+\s+){{0,4}}?rate\s+cut\b", _FLAGS),
    ),
)


def _prev_word(text: str, lo: int, pos: int) -> str:
    m = re.search(r"([A-Za-z]+)\W*$", text[lo:pos])
    return m.group(1).lower() if m else ""


def _rate_decisions(
    text: str, sents: list[tuple[int, int]], entities: list[Entity], quantities: list[Quantity]
) -> list[RateDecision]:
    role_spans = [(e.evidence.start, e.evidence.end) for e in entities if e.kind == "role"]
    banks = [
        e
        for e in entities
        if e.kind == "central_bank"
        and not any(rs <= e.evidence.start and e.evidence.end <= re_ for rs, re_ in role_spans)
    ]
    out: list[RateDecision] = []
    for s, e in sents:
        sentence = text[s:e]
        if sentence.rstrip().endswith("?") or _HEDGE.search(sentence):
            continue
        actions: list[tuple[int, int, str, str, float]] = []
        for rule, action, conf, rx in _RATE_ACTIONS:
            for m in rx.finditer(text, s, e):
                actions.append((m.start(), m.end(), action, rule, conf))
        actions.sort()
        deduped: list[tuple[int, int, str, str, float]] = []
        for act in actions:
            if deduped and act[0] < deduped[-1][1]:
                continue  # overlapping alternative reading of the same words
            deduped.append(act)
        for i, (a_start, a_end, action, rule, conf) in enumerate(deduped):
            prior = [b for b in banks if s <= b.evidence.start and b.evidence.end <= a_start]
            if not prior:
                continue  # no central bank named before the verb: no subject, no event
            bank = max(prior, key=lambda b: b.evidence.end)
            if a_start - bank.evidence.end > _MAX_BANK_GAP:
                continue
            if action != "hold" and _NEGATION.search(text[bank.evidence.end : a_start]):
                continue
            seg_end = deduped[i + 1][0] if i + 1 < len(deduped) else e
            size = level = rng = None
            for q in quantities:
                if not (a_start <= q.evidence.start and q.evidence.end <= seg_end):
                    continue
                prev = _prev_word(text, a_start, q.evidence.start)
                if q.kind == "basis_points" and size is None and prev not in {"to", "at"}:
                    size = FieldValue(q.rule_id, q.confidence, q.evidence, "size_bp", q.value, "bp")
                elif q.kind == "percent" and prev == "by" and size is None and q.value is not None:
                    size = FieldValue("EVT-RATE-SIZE-PCT-BY", 0.85, q.evidence, "size_bp", q.value * 100, "bp")
                elif q.kind == "percent" and prev in {"to", "at"} and level is None:
                    level = FieldValue("EVT-RATE-LEVEL", 0.9, q.evidence, "level_pct", q.value, "percent")
                elif q.kind == "range" and q.unit == "percent" and prev in {"to", "at"} and rng is None:
                    rng = FieldValue(
                        "EVT-RATE-TARGET-RANGE", 0.9, q.evidence, "target_range_pct", (q.low, q.high), "percent"
                    )
            bank_f = FieldValue(bank.rule_id, bank.confidence, bank.evidence, "central_bank", bank.canonical)
            act_f = FieldValue(rule, conf, _ev(text, a_start, a_end), "action", action)
            ends = [a_end] + [f.evidence.end for f in (size, level, rng) if f]
            out.append(
                RateDecision(
                    rule,
                    round(min(bank.confidence, conf), 2),
                    _ev(text, bank.evidence.start, max(ends)),
                    bank_f,
                    act_f,
                    size,
                    level,
                    rng,
                )
            )
    return out


_VAL = re.compile(rf"(?<![\w.%])(?P<sign>[+\-−])?(?P<n>{_NUM})\s?(?P<u>%|bn|[kKMm])?(?![\w%])")
_VAL_MULT = {"k": Decimal(10) ** 3, "m": Decimal(10) ** 6, "bn": Decimal(10) ** 9}
_FORECAST_BEFORE = re.compile(
    r"(?:expected|expectations?|forecasts?|consensus|estimates?|est\.?|exp\.?|polled|anticipated|projected)"
    r"\W*(?:of|at|to be|near|for)?\W*$",
    _FLAGS,
)
_FORECAST_AFTER = re.compile(
    r"^\s*\)?\s*(?:was |were )?(?:expected|forecasts?|consensus|estimates?|est\b|exp\b|projected|polled)", _FLAGS
)
_PREVIOUS_BEFORE = re.compile(
    r"(?:prior|previous|previously|prev\.?|revised from|from|last month|last reading)\W*(?:reading|month|print|figure)?\W*$",
    _FLAGS,
)
_PREVIOUS_AFTER = re.compile(r"^\s*\)?\s*(?:prior|previous|prev\b)", _FLAGS)
_PREVIEW = re.compile(
    r"\bahead of(?!\s+(?:expectations|forecasts?|consensus|estimates))\b|\bdue\b|\bwill\b|\bset to\b|\bscheduled\b|"
    r"\bawaits?\b|\bpreview\b|\bbefore\b|\bupcoming\b|\blooms?\b|\bbrace[sd]?\b",
    _FLAGS,
)
_GAP_OK = {
    "rose",
    "rises",
    "rise",
    "climbed",
    "climbs",
    "fell",
    "falls",
    "fall",
    "dropped",
    "drops",
    "grew",
    "grows",
    "grow",
    "came",
    "in",
    "at",
    "printed",
    "prints",
    "was",
    "is",
    "up",
    "down",
    "increased",
    "decreased",
    "slowed",
    "accelerated",
    "eased",
    "jumped",
    "by",
    "to",
    "a",
    "an",
    "the",
    "its",
    "yoy",
    "mom",
    "qoq",
    "y",
    "m",
    "q",
    "annual",
    "annually",
    "monthly",
    "headline",
    "core",
    "price",
    "index",
    "add",
    "adds",
    "added",
    "gained",
    "gains",
    "shed",
    "sheds",
    "lost",
    "unexpectedly",
    "surprisingly",
    "year",
    "on",
    "over",
    "month",
    "quarter",
    "us",
    "u",
    "s",
    "advance",
    "flash",
    "final",
    "initial",
    "preliminary",
    "reading",
    "unchanged",
    "declined",
    "holds",
    "steady",
    "jobs",
    "payrolls",
    "for",
    "of",
}
_FALL_WORDS = {"fell", "falls", "fall", "dropped", "drops", "decreased", "shed", "sheds", "lost", "declined"}


def _split_value(m: re.Match[str]) -> tuple[Decimal, str] | None:
    raw, unit = m.group("n"), m.group("u")
    if unit is None and "." not in raw:
        return None  # a bare integer is a date, a count of something else, a year
    val = _dec(raw)
    if m.group("sign") in {"-", "−"}:
        val = -val
    if unit == "%":
        return val, "percent"
    if unit:
        return val * _VAL_MULT[unit.lower()], "count"
    return val, "number"


def _data_releases(text: str, sents: list[tuple[int, int]], entities: list[Entity]) -> list[DataRelease]:
    inds = [e for e in entities if e.kind == "indicator"]
    out: list[DataRelease] = []
    for s, e in sents:
        here = [i for i in inds if s <= i.evidence.start < e]
        for k, ind in enumerate(here):
            seg_end = here[k + 1].evidence.start if k + 1 < len(here) else e
            seg_start = ind.evidence.end
            actual = forecast = previous = None
            for m in _VAL.finditer(text, seg_start, seg_end):
                parsed = _split_value(m)
                if parsed is None:
                    continue
                val, unit = parsed
                before = text[max(seg_start, m.start() - 24) : m.start()]
                after = text[m.end() : min(seg_end, m.end() + 24)]
                ev = _ev(text, m.start(), m.end())
                if _FORECAST_BEFORE.search(before) or _FORECAST_AFTER.match(after):
                    if forecast is None:
                        forecast = FieldValue("EVT-DATA-FORECAST", 0.9, ev, "forecast", val, unit)
                elif _PREVIOUS_BEFORE.search(before) or _PREVIOUS_AFTER.match(after):
                    if previous is None:
                        previous = FieldValue("EVT-DATA-PREVIOUS", 0.9, ev, "previous", val, unit)
                elif actual is None and forecast is None and previous is None:
                    gap = text[seg_start : m.start()]
                    words = [w.lower() for w in re.findall(r"[A-Za-z]+", gap)]
                    if any(w not in _GAP_OK for w in words) or _PREVIEW.search(text[s : m.end()]):
                        break  # something unmodelled sits between the name and the number: say nothing
                    neg = any(w in _FALL_WORDS for w in words) and "to" not in words and val > 0
                    actual = FieldValue(
                        "EVT-DATA-ACTUAL-NEG" if neg else "EVT-DATA-ACTUAL",
                        0.8 if neg else 0.85,
                        ev,
                        "actual",
                        -val if neg else val,
                        unit,
                    )
            if actual is None:
                continue  # a preview or a mention, not a release
            surprise = None
            if forecast is not None and forecast.unit == actual.unit:
                diff = actual.value - forecast.value
                sign = (diff > 0) - (diff < 0)
                lo = min(actual.evidence.start, forecast.evidence.start)
                hi = max(actual.evidence.end, forecast.evidence.end)
                surprise = Surprise(
                    "EVT-DATA-SURPRISE",
                    round(min(actual.confidence, forecast.confidence), 2),
                    _ev(text, lo, hi),
                    sign,
                    diff,
                    actual.unit or "",
                )
            fields = [f for f in (actual, forecast, previous) if f]
            ind_f = FieldValue(ind.rule_id, ind.confidence, ind.evidence, "indicator", ind.canonical)
            out.append(
                DataRelease(
                    "EVT-DATA-RELEASE",
                    round(min(f.confidence for f in [ind_f, *fields]), 2),
                    _ev(text, ind.evidence.start, max(f.evidence.end for f in fields)),
                    ind_f,
                    ind.note or "other",
                    actual,
                    forecast,
                    previous,
                    surprise,
                )
            )
    return out


# --------------------------------------------------------------------------- API


def extract(text: str, *, reference_time: datetime) -> ExtractionResult:
    """Extract entities, quantities, times and events from one piece of news text.

    ``reference_time`` must be timezone-aware; relative expressions ("tomorrow",
    "in 2 hours") resolve against it and nothing else.
    """
    if reference_time.tzinfo is None or reference_time.utcoffset() is None:
        raise ValueError("reference_time must be timezone-aware")
    sents = _sentences(text)
    entities = _extract_entities(text, sents)
    quantities = _extract_quantities(text)
    times = _extract_times(text, reference_time, sents)
    events: list[RateDecision | DataRelease] = [
        *_rate_decisions(text, sents, entities, quantities),
        *_data_releases(text, sents, entities),
    ]
    events.sort(key=lambda ev: (ev.evidence.start, ev.rule_id))
    return ExtractionResult(text, reference_time, tuple(entities), tuple(quantities), tuple(times), tuple(events))
