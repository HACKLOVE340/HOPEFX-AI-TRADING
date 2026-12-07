"""Financial-news information extraction (domain 15).

Every headline below is SYNTHETIC: written for these tests, attributed to no
publication, and the figures are invented. The module under test is not wired
into trading; it returns structured data with evidence spans only.
"""

from __future__ import annotations

import ast
import dataclasses
import json
import pathlib
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from ai.nlp.extract import (
    DataRelease,
    Evidence,
    RateDecision,
    extract,
    to_dict,
)

REF = datetime(2026, 11, 8, 12, 0, tzinfo=timezone.utc)  # a Sunday
MODULE = pathlib.Path(__file__).resolve().parents[2] / "ai" / "nlp" / "extract.py"


def run(text: str, ref: datetime = REF):
    return extract(text, reference_time=ref)


def ents(text: str, kind: str | None = None):
    return [(e.kind, e.canonical) for e in run(text).entities if kind in (None, e.kind)]


def _all_evidence(obj, out=None):
    out = [] if out is None else out
    if isinstance(obj, Evidence):
        out.append(obj)
    elif dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        for f in dataclasses.fields(obj):
            _all_evidence(getattr(obj, f.name), out)
    elif isinstance(obj, (list, tuple)):
        for x in obj:
            _all_evidence(x, out)
    return out


HEADLINES = [
    "Fed cuts rates by 25bp to 4.25%-4.50%, Chair says more to come",
    "US CPI rose 0.4% in October vs 0.3% expected, prior 0.2%",
    "Gold slips to $2,350 an ounce ahead of NFP on Friday",
    "ECB delivers 25bp rate cut on Thursday; BoE holds rates at 5.25%",
    "Nonfarm payrolls 150K vs 180K expected, previous 200K",
    "EUR/USD steady near 1.0850 as DXY firms; US10Y at 4.2%",
    "Fed Chair signals patience; gold may rally if CPI cools tomorrow",
]


# ------------------------------------------------------------- provenance contract
@pytest.mark.parametrize("text", HEADLINES)
def test_every_extraction_has_rule_confidence_and_exact_evidence(text):
    res = run(text)
    items = [*res.entities, *res.quantities, *res.times, *res.events]
    assert items, text
    for item in items:
        assert item.rule_id
        assert 0.0 < item.confidence <= 1.0
    evs = _all_evidence(list(items))
    assert evs
    for ev in evs:
        assert 0 <= ev.start < ev.end <= len(text)
        assert text[ev.start : ev.end] == ev.text


@pytest.mark.parametrize("text", HEADLINES)
def test_result_is_deterministic_and_json_serialisable(text):
    assert run(text) == run(text)
    json.dumps(to_dict(run(text)))


def test_naive_reference_time_is_refused():
    with pytest.raises(ValueError, match="timezone-aware"):
        extract("Fed holds rates steady", reference_time=datetime(2026, 11, 8, 12, 0))


def test_empty_and_unmatched_text_yield_nothing():
    for text in ["", "   ", "The quick brown fox jumps over the lazy dog.", "Markets were quiet."]:
        res = run(text)
        assert not (res.entities or res.quantities or res.times or res.events), text


# ------------------------------------------------------------------------ entities
def test_central_banks_by_acronym_and_name():
    text = "FOMC, ECB, Bank of England, BoJ, PBoC, SNB, RBA and Bank of Canada meet; the Federal Reserve waits."
    assert [c for _, c in ents(text, "central_bank")] == [
        "FED",
        "ECB",
        "BOE",
        "BOJ",
        "PBOC",
        "SNB",
        "RBA",
        "BOC",
        "FED",
    ]


def test_fed_up_is_not_the_central_bank_but_the_fed_is():
    assert ents("Traders are Fed up with mixed messages", "central_bank") == []
    assert ents("Retail is fed up with higher prices", "central_bank") == []
    assert ents("Fed-up voters stay home", "central_bank") == []
    assert ents("The Fed waits", "central_bank") == [("central_bank", "FED")]
    assert ents("Fed's Chair waits", "central_bank") == [("central_bank", "FED")]


def test_regional_reserve_bank_is_not_the_federal_reserve():
    assert ents("Federal Reserve Bank of Dallas publishes its survey", "central_bank") == []


def test_instruments_and_currencies():
    res = run("EUR/USD and XAUUSD steady while the dollar index and US10Y firm; the yen slips against GBPJPY")
    got = {(e.kind, e.canonical) for e in res.entities}
    assert ("instrument", "EURUSD") in got
    assert ("instrument", "XAUUSD") in got
    assert ("instrument", "DXY") in got
    assert ("instrument", "US10Y") in got
    assert ("currency", "JPY") in got
    # a pair is not also two currencies
    assert not [e for e in res.entities if e.kind == "currency" and e.canonical in {"EUR", "USD"}]


def test_gold_is_an_instrument_only_in_a_market_sentence():
    assert ents("Gold climbs to a record as traders eye CPI", "instrument") == [("instrument", "XAU")]
    assert ents("Spot gold rose $12 an ounce", "instrument") == [("instrument", "XAU")]


@pytest.mark.parametrize(
    "text",
    [
        "She wore a gold dress to the gala",  # colour, no market context
        "The team won gold at the games",
        "Olympic gold medal ceremony draws record crowds",  # 'record' is a market word, but medal rules it out
        "A gold-plated tap and a gold ring",
        "The Gold Coast hosts a surf festival",
        "Rose gold iPhone prices drop",  # jewellery colour, even with a 'prices' word
        "Gold is a colour",
        "gold",
    ],
)
def test_gold_as_colour_or_medal_is_not_extracted(text):
    assert ents(text, "instrument") == []


def test_gold_confidence_is_lower_without_strong_market_words():
    weak = run("Gold gains as traders eye CPI").entities[0]
    strong = run("Spot gold gains $5 an ounce").entities[0]
    assert weak.confidence < strong.confidence
    assert "market context" in weak.note


def test_indicators_acronym_and_spelled_out_but_case_sensitive_acronyms():
    got = ents(
        "CPI, consumer price index, NFP, non-farm payrolls, PCE, GDP, ISM manufacturing PMI, "
        "the unemployment rate and initial jobless claims",
        "indicator",
    )
    assert [c for _, c in got] == [
        "CPI",
        "CPI",
        "NFP",
        "NFP",
        "PCE",
        "GDP",
        "PMI",
        "UNEMPLOYMENT_RATE",
        "JOBLESS_CLAIMS",
    ]
    assert ents("a cpi pmi nfp lowercase soup", "indicator") == []
    pmi = next(e for e in run("ISM manufacturing PMI fell").entities if e.canonical == "PMI")
    assert pmi.evidence.text == "ISM manufacturing PMI"


def test_roles_are_extracted_by_title_not_by_name():
    res = run("Fed Chair Example Person, the ECB President and BoE Governor spoke; Treasury Secretary too")
    roles = [e.canonical for e in res.entities if e.kind == "role"]
    assert roles == ["FED:CHAIR", "ECB:PRESIDENT", "BOE:GOVERNOR", "US_TREASURY:SECRETARY"]
    assert "Example" not in " ".join(e.evidence.text for e in res.entities)
    assert [e.canonical for e in run("Fed vice chair speaks").entities if e.kind == "role"] == ["FED:VICE_CHAIR"]


# ---------------------------------------------------------------------- quantities
def _q(text):
    return [(q.kind, q.value, q.unit, q.low, q.high) for q in run(text).quantities]


def test_percentages_and_signs():
    assert _q("Inflation 3.1% and growth -0.2%, then 2 percent") == [
        ("percent", Decimal("3.1"), "percent", None, None),
        ("percent", Decimal("-0.2"), "percent", None, None),
        ("percent", Decimal("2"), "percent", None, None),
    ]


def test_basis_points_are_normalised_to_bp():
    got = _q("25bp, 50 bps, 75 basis points and a 25-basis-point move, plus a quarter-point and half-point")
    assert [(k, v, u) for k, v, u, _, _ in got] == [
        ("basis_points", Decimal(x), "bp") for x in (25, 50, 75, 25, 25, 50)
    ]


def test_prices_with_currency_and_unit():
    got = {(q.kind, q.value, q.unit, q.per) for q in run("Gold at $2,350.50 an ounce and $40 per barrel").quantities}
    assert ("price", Decimal("2350.50"), "USD", "ounce") in got
    assert ("price", Decimal(40), "USD", "barrel") in got
    q = run("The fund raised US$5 billion and EUR 250 million, then 1,000 EUR").quantities
    assert [(x.kind, x.value, x.unit) for x in q] == [
        ("amount", Decimal(5_000_000_000), "USD"),
        ("price", Decimal(1000), "EUR"),
    ]
    assert [x.confidence for x in run("$10 and US$10").quantities] == [0.85, 0.95]  # bare $ may be CAD/AUD


def test_ranges_with_units_and_no_double_counting():
    res = run("Target range 4.25%-4.50%, gold between $2,300-2,350, a 25 to 50bp move, dated 2024-05")
    ranges = [(q.low, q.high, q.unit) for q in res.quantities if q.kind == "range"]
    assert ranges == [
        (Decimal("4.25"), Decimal("4.50"), "percent"),
        (Decimal("2300"), Decimal("2350"), "USD"),
        (Decimal("25"), Decimal("50"), "bp"),
    ]
    # endpoints are not also reported on their own
    assert [q for q in res.quantities if q.kind != "range"] == []


def test_unitless_number_pairs_are_not_quantities():
    assert _q("Pages 12-14 of the 2024-05 report, 3 to 5 people") == []


# ------------------------------------------------------------------------ times
def test_relative_words_resolve_against_reference_only():
    ref = datetime(2026, 11, 9, 23, 30, tzinfo=timezone(timedelta(hours=-5)))  # reference's own local date is used
    got = {
        t.evidence.text: t.resolved
        for t in extract("CPI today, NFP tomorrow, FOMC yesterday", reference_time=ref).times
    }
    assert got == {"today": date(2026, 11, 9), "tomorrow": date(2026, 11, 10), "yesterday": date(2026, 11, 8)}


def test_changing_the_reference_changes_the_answer():
    a = run("Decision tomorrow").times[0].resolved
    b = run("Decision tomorrow", REF + timedelta(days=3)).times[0].resolved
    assert b - a == timedelta(days=3)


def test_durations_in_and_ago():
    res = run("Data due in 2 hours; the Fed spoke 30 minutes ago and in a week; an hour ago too")
    got = {t.evidence.text: t.resolved for t in res.times}
    assert got["in 2 hours"] == REF + timedelta(hours=2)
    assert got["30 minutes ago"] == REF - timedelta(minutes=30)
    assert got["in a week"] == date(2026, 11, 15)
    assert got["an hour ago"] == REF - timedelta(hours=1)


def test_weekday_phrases_are_explicit_and_lower_confidence():
    res = run("this Wednesday, next Sunday and last Friday")
    got = {t.evidence.text: (t.resolved, t.confidence) for t in res.times}
    assert got["this Wednesday"][0] == date(2026, 11, 11)
    assert got["next Sunday"][0] == date(2026, 11, 15)  # strictly after a Sunday reference
    assert got["last Friday"][0] == date(2026, 11, 6)
    assert all(c <= 0.6 for _, c in got.values())
    # a bare weekday is ambiguous; no rule guesses it
    assert run("NFP on Friday").times == ()


def test_absolute_dates():
    got = {t.evidence.text: t.resolved for t in run("2026-11-12, Nov 12, 2026 and 13 November 2026").times}
    assert got["2026-11-12"] == date(2026, 11, 12)
    assert got["Nov 12, 2026"] == date(2026, 11, 12)
    assert got["13 November 2026"] == date(2026, 11, 13)
    assert run("2026-13-45").times == ()  # impossible date: nothing
    noyear = run("Meeting on Dec 9").times[0]
    assert noyear.resolved == date(2026, 12, 9) and noyear.confidence < 0.7
    assert run("Meeting on Jan 9").times[0].resolved == date(2027, 1, 9)  # next occurrence after the reference


def test_may_the_verb_is_not_a_month():
    assert run("Gold may 5% higher").times == ()


def test_clock_times_and_date_clock_combination():
    res = run("US CPI at 08:30 EST on 2026-11-12; ECB at 13:15 CET")
    clocks = [t for t in res.times if t.kind == "time_of_day"]
    assert [(t.clock, t.utc_offset_minutes) for t in clocks] == [("08:30", -300), ("13:15", 60)]
    assert run("data at 08:30 ET").times == ()  # 'ET' is DST-ambiguous: not guessed
    one = run("Release at 12:30 GMT on 2026-11-12").times
    combined = [t for t in one if t.kind == "datetime"]
    assert combined[0].resolved == datetime(2026, 11, 12, 12, 30, tzinfo=timezone.utc)
    # two dates: ambiguous, so no combination
    assert not [t for t in run("From 2026-11-12 to 2026-11-13 at 12:30 GMT").times if t.kind == "datetime"]


# ------------------------------------------------------------------ rate decisions
def _rd(text):
    return [e for e in run(text).events if isinstance(e, RateDecision)]


def test_rate_cut_with_size_and_target_range_and_evidence():
    text = "Fed cuts rates by 25bp to 4.25%-4.50%, Chair says more to come"
    (ev,) = _rd(text)
    assert (ev.central_bank.value, ev.action.value) == ("FED", "cut")
    assert ev.size_bp.value == Decimal(25) and ev.size_bp.evidence.text == "25bp"
    assert ev.target_range_pct.value == (Decimal("4.25"), Decimal("4.50"))
    assert ev.target_range_pct.evidence.text == "4.25%-4.50%"
    assert ev.action.evidence.text == "cuts rates"
    assert ev.evidence.text == "Fed cuts rates by 25bp to 4.25%-4.50%"
    assert ev.central_bank.rule_id.startswith("ENT-CB-") and ev.action.rule_id == "EVT-RATE-CUT-VERB"


def test_hike_hold_and_noun_forms():
    (h,) = _rd("BoE raises its key interest rate by half a point")  # 'half a point' is not 'half-point'
    assert (h.central_bank.value, h.action.value) == ("BOE", "hike") and h.size_bp is None
    (h,) = _rd("RBA hikes rates by 0.25% to 4.35%")
    assert h.size_bp.value == Decimal("25.00") and h.level_pct.value == Decimal("4.35")
    (h,) = _rd("ECB delivers 25bp rate cut on Thursday")
    assert (h.action.value, h.action.rule_id, h.size_bp.value) == ("cut", "EVT-RATE-CUT-NOUN", Decimal(25))
    (h,) = _rd("BoJ leaves rates unchanged at 0.10%")
    assert (h.action.value, h.level_pct.value) == ("hold", Decimal("0.10"))
    (h,) = _rd("SNB makes no change to rates")
    assert h.action.value == "hold"
    (h,) = _rd("Fed delivers quarter-point rate hike")
    assert (h.action.value, h.size_bp.value) == ("hike", Decimal(25))


def test_hold_steady_without_a_rate_noun_has_lower_confidence():
    (steady,) = _rd("Fed holds steady")
    (explicit,) = _rd("Fed holds rates at 5.25%")
    assert steady.confidence < explicit.confidence


def test_two_banks_two_decisions_in_one_sentence():
    evs = _rd("Fed holds rates at 5.50% but ECB cuts rates by 25bp")
    assert [(e.central_bank.value, e.action.value) for e in evs] == [("FED", "hold"), ("ECB", "cut")]
    assert evs[0].size_bp is None and evs[1].size_bp.value == Decimal(25)
    assert evs[0].level_pct.value == Decimal("5.50") and evs[1].level_pct is None


@pytest.mark.parametrize(
    "text",
    [
        "Fed could cut rates in March, traders say",  # speculation
        "ECB expected to hold rates on Thursday",
        "Will the Fed raise rates?",
        "Markets price in a Fed rate cut",  # a noun after pricing, not a decision
        "Fed up with rate hikes, borrowers protest",  # the adjective
        "Fed Chair raises concerns about rates",  # role, and not a decision
        "BoE did not cut rates",
        "Fed refuses to cut rates",
        "ECB raises growth forecast, holds nothing",  # 'raises' is not followed by a rate
        "Acme Corp cuts rates for shipping",  # no central bank
        "Rates cut by 25bp",  # no subject named
        "Fed official says a rate hike is possible",
    ],
)
def test_non_decisions_yield_no_rate_event(text):
    assert _rd(text) == [], text


# ------------------------------------------------------------------ data releases
def _dr(text):
    return [e for e in run(text).events if isinstance(e, DataRelease)]


def test_release_with_actual_forecast_previous_and_positive_surprise():
    text = "US CPI rose 0.4% in October vs 0.3% expected, prior 0.2%"
    (ev,) = _dr(text)
    assert (ev.indicator.value, ev.event_type) == ("CPI", "inflation")
    assert (ev.actual.value, ev.forecast.value, ev.previous.value) == (Decimal("0.4"), Decimal("0.3"), Decimal("0.2"))
    assert (ev.actual.evidence.text, ev.forecast.evidence.text, ev.previous.evidence.text) == ("0.4%", "0.3%", "0.2%")
    assert ev.surprise.sign == 1 and ev.surprise.magnitude == Decimal("0.1") and ev.surprise.unit == "percent"
    assert text[ev.surprise.evidence.start : ev.surprise.evidence.end] == "0.4% in October vs 0.3%"


def test_negative_surprise_and_count_units():
    (ev,) = _dr("Nonfarm payrolls 150K vs 180K expected, previous 200K")
    assert (ev.actual.value, ev.forecast.value, ev.previous.value) == (150000, 180000, 200000)
    assert ev.actual.unit == "count" and ev.surprise.sign == -1 and ev.surprise.magnitude == -30000
    assert ev.event_type == "employment"


def test_in_line_result_has_zero_surprise():
    (ev,) = _dr("Eurozone GDP grew 0.3% in Q3, in line with 0.3% forecast")
    assert ev.surprise.sign == 0


def test_forecast_and_previous_phrasings():
    (ev,) = _dr("US PCE rose to 2.8% from 2.6%, above the 2.7% consensus")
    assert (ev.actual.value, ev.previous.value, ev.forecast.value) == (Decimal("2.8"), Decimal("2.6"), Decimal("2.7"))
    (ev,) = _dr("Unemployment rate 4.1% (forecast 4.0%, previous 4.0%)")
    assert ev.indicator.value == "UNEMPLOYMENT_RATE" and ev.surprise.sign == 1
    (ev,) = _dr("ISM manufacturing PMI 48.2, exp. 49.5, prior 47.9")
    assert (ev.actual.value, ev.forecast.value, ev.previous.value) == (
        Decimal("48.2"),
        Decimal("49.5"),
        Decimal("47.9"),
    )
    assert ev.actual.unit == "number"


def test_surprise_sign_is_numeric_not_a_trading_direction():
    (ev,) = _dr("Unemployment rate 4.4% vs 4.2% expected")
    assert ev.surprise.sign == 1  # higher than forecast; nothing says 'bullish' or 'bearish'
    assert not hasattr(ev, "direction") and not hasattr(ev.surprise, "direction")


def test_falling_verb_negates_a_change_but_not_a_level():
    (ev,) = _dr("US retail sales fell 0.3% in October")
    assert ev.actual.value == Decimal("-0.3") and ev.actual.rule_id == "EVT-DATA-ACTUAL-NEG"
    (ev,) = _dr("Unemployment rate fell to 4.1%")
    assert ev.actual.value == Decimal("4.1")


def test_no_surprise_when_units_differ_or_forecast_missing():
    (ev,) = _dr("US CPI rose 0.4%")
    assert ev.forecast is None and ev.surprise is None
    (ev,) = _dr("Nonfarm payrolls 150K vs 4.0% expected")
    assert ev.surprise is None


def test_two_indicators_in_one_sentence_are_separate_events():
    evs = _dr("US CPI rose 0.4% vs 0.3% expected, PCE 0.2% vs 0.2% expected")
    assert [(e.indicator.value, e.surprise.sign) for e in evs] == [("CPI", 1), ("PCE", 0)]


@pytest.mark.parametrize(
    "text",
    [
        "US CPI due Wednesday, expected 0.3%",  # preview: forecast only
        "Gold edges up 0.4% ahead of CPI",  # the 0.4% belongs to gold
        "Gold rises 0.4% after CPI",
        "Traders brace for NFP; consensus 180K",
        "CPI will be released at 8:30",
        "What does CPI mean for rates?",
        "Why GDP 2024 matters",  # a bare integer is not a value
        "Everything you need to know about PCE",
    ],
)
def test_previews_and_mentions_are_not_releases(text):
    assert _dr(text) == [], text


def test_event_type_strings_match_the_calendars_enum_when_importable():
    values = {
        e.event_type
        for text in ["US CPI 0.4%", "NFP 150K", "GDP grew 0.3%", "PMI 48.2", "retail sales rose 0.1%"]
        for e in _dr(text)
    }
    assert values == {"inflation", "employment", "gdp", "pmi", "retail_sales"}
    try:
        from news.economic_calendar import EventType
    except Exception:  # the news package needs network dependencies not present in every env
        pytest.skip("news package not importable here")
    assert values | {"central_bank"} <= {m.value for m in EventType}


# --------------------------------------------------------------------- full text
def test_realistic_multi_sentence_wire():
    text = (
        "Gold slips to $2,350 an ounce as the dollar index firms. US CPI rose 0.4% in October vs 0.3% expected; "
        "the Fed cuts rates by 25bp to 4.25%-4.50% on Thursday. "
        "Fed Chair holds a press conference at 14:30 GMT tomorrow."
    )
    res = run(text)
    assert [type(e).__name__ for e in res.events] == ["DataRelease", "RateDecision"]
    assert {e.canonical for e in res.entities if e.kind == "instrument"} == {"XAU", "DXY"}
    assert any(
        t.rule_id == "TIME-DATE-CLOCK" and t.resolved == datetime(2026, 11, 9, 14, 30, tzinfo=timezone.utc)
        for t in res.times
    )
    # "U.S." does not end a sentence
    assert [type(e).__name__ for e in run("U.S. CPI rose 0.4% vs 0.3% expected").events] == ["DataRelease"]


# --------------------------------------------------------- not-wired / hygiene
def test_module_is_standard_library_only_and_never_reads_the_clock():
    tree = ast.parse(MODULE.read_text())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
    stdlib = {"__future__", "dataclasses", "re", "datetime", "decimal", "typing"}
    assert imported <= stdlib, imported - stdlib
    src = MODULE.read_text()
    assert not re.search(r"\b(?:now|utcnow|today)\s*\(|time\.time|monotonic", src)


def test_nothing_in_the_trading_path_imports_the_extractor():
    root = MODULE.parents[2]
    offenders = []
    for pkg in ("core", "risk", "execution", "strategies", "strategy", "brokers", "ml"):
        for f in (root / pkg).rglob("*.py"):
            if "ai.nlp" in f.read_text(errors="ignore"):
                offenders.append(str(f.relative_to(root)))
    assert offenders == []
