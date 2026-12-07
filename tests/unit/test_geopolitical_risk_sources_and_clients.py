"""news/geopolitical_risk.py — the parts that talk to the outside world, and the pure code behind them.

``test_geopolitical_risk.py`` covers the dataclasses and the scoring entry points and
``test_geopolitical_warn_once.py`` the "all sources down" warning.  Left uncovered (38%) were the four
HTTP fetchers, the source cascade that chooses between them, the cache refresh, the poll loop, the
World Monitor URL builder / API client / self-host config / layer config, and the assessment helpers.
This is a risk surface, not decoration: ``get_gold_trading_signal`` feeds a BUY/SELL/HOLD direction.

Transport is faked at the one seam the module owns — ``aiohttp.ClientSession`` — by ``FakeHTTP``, which
answers by URL fragment and records every request.  Nothing inside ``news.geopolitical_risk`` is
replaced except, where a test is about the *cascade* or the *cache* rather than a fetcher, the
sibling fetch methods (so one function is under test at a time).  No test sleeps: the poll loop's
sleeps are replaced, and the background task is cancelled during its own stagger.

The four defects once pinned here as ``xfail(strict=True)`` (no data read as bearish, the stale cache
re-stamped fresh on every poll, the gold factory damping again on every call, layer config leaking between
instances) were fixed on 2026-12-07; their tests are now ordinary regression tests.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
from datetime import datetime, timedelta, timezone

import aiohttp
import pytest

import news.geopolitical_risk as geo
from news.geopolitical_risk import (
    CountryRisk,
    CustomDataLayerConfig,
    GeopoliticalEvent,
    GeopoliticalEventType,
    GeopoliticalRiskAssessment,
    GeopoliticalRiskProvider,
    GoldImpact,
    RiskSeverity,
    WorldMonitorAPIClient,
    WorldMonitorIntegration,
    WorldMonitorSelfHostConfig,
)

UTC = timezone.utc
LOGGER = "news.geopolitical_risk"


# ── Transport double ──────────────────────────────────────────────────────────


class _HTTPError(aiohttp.ClientError):
    """What ``response.raise_for_status()`` raises for a 4xx/5xx."""


class _Response:
    def __init__(self, status: int, payload, json_error: Exception | None):
        self.status = status
        self._payload = payload
        self._json_error = json_error

    def raise_for_status(self) -> None:
        if self.status >= 400:
            raise _HTTPError(f"HTTP {self.status}")

    async def json(self, content_type=None):
        if self._json_error is not None:
            raise self._json_error
        return self._payload


class _GetContext:
    def __init__(self, http: FakeHTTP, url: str, params):
        self._http = http
        self._url = url
        self._params = params

    async def __aenter__(self) -> _Response:
        return self._http._answer(self._url, self._params)

    async def __aexit__(self, *exc) -> bool:
        return False


class _Session:
    def __init__(self, http: FakeHTTP):
        self._http = http

    async def __aenter__(self) -> _Session:
        return self

    async def __aexit__(self, *exc) -> bool:
        return False

    def get(self, url: str, params=None) -> _GetContext:
        return _GetContext(self._http, url, params)


class FakeHTTP:
    """Stands in for ``aiohttp.ClientSession``: routes by URL fragment, records requests."""

    def __init__(self) -> None:
        self._routes: list[tuple[str, int, object, Exception | None, Exception | None]] = []
        self.requests: list[dict] = []
        self.session_kwargs: list[dict] = []
        self.fail_open: Exception | None = None

    def route(self, fragment: str, payload=None, *, status: int = 200, raises=None, json_error=None) -> None:
        self._routes.append((fragment, status, payload, raises, json_error))

    def __call__(self, *args, **kwargs) -> _Session:
        if self.fail_open is not None:
            raise self.fail_open
        self.session_kwargs.append(kwargs)
        return _Session(self)

    def _answer(self, url: str, params) -> _Response:
        self.requests.append({"url": url, "params": params})
        for fragment, status, payload, raises, json_error in self._routes:
            if fragment in url:
                if raises is not None:
                    raise raises
                return _Response(status, payload, json_error)
        return _Response(404, {}, None)

    def urls(self) -> list[str]:
        return [r["url"] for r in self.requests]


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    """The suite runs with CI markers set; these tests are about the non-CI branches."""
    monkeypatch.delenv("HOPEFX_CI", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("APP_ENV", "development")
    for name in ("ENABLE_GEOPOLITICAL_RISK", "ACLED_API_KEY", "ACLED_EMAIL"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def http(monkeypatch) -> FakeHTTP:
    fake = FakeHTTP()
    monkeypatch.setattr(geo.aiohttp, "ClientSession", fake)
    return fake


@pytest.fixture
def provider() -> GeopoliticalRiskProvider:
    return GeopoliticalRiskProvider({"api_endpoint": "http://wm.test/"})


def _ev(**kw) -> GeopoliticalEvent:
    base = dict(
        event_type=GeopoliticalEventType.CONFLICT,
        severity=RiskSeverity.MEDIUM,
        title="t",
        description="d",
        region="R",
        countries=[],
    )
    base.update(kw)
    return GeopoliticalEvent(**base)


def _ms(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


# ── World Monitor REST fetcher ────────────────────────────────────────────────


class TestFetchFromWorldMonitor:
    ACLED_TS = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)

    async def test_all_four_endpoints_become_typed_events(self, provider, http):
        http.route(
            "list-acled-events",
            {
                "events": [
                    {
                        "country": "Ukraine",
                        "admin1": "Donetsk",
                        "eventType": "Battles",
                        "fatalities": 150,
                        "occurredAt": _ms(self.ACLED_TS),
                        "actors": ["A", "B"],
                        "source": "wire",
                        "location": {"latitude": 48.0, "longitude": 37.8},
                    }
                ]
            },
        )
        http.route(
            "list-ucdp-events",
            {
                "events": [
                    {
                        "country": "Sudan",
                        "deathsBest": 11,
                        "dateStart": _ms(self.ACLED_TS),
                        "violenceType": "state-based",
                        "sideA": "Gov",
                        "sideB": "Rebels",
                        "sourceOriginal": "report",
                        "location": {"latitude": 15.5, "longitude": 32.5},
                    }
                ]
            },
        )
        http.route(
            "get-risk-scores",
            {"strategicRisks": [{"score": 85, "region": "MENA", "factors": ["war", "oil"]}]},
        )
        http.route(
            "list-internet-outages",
            {
                "outages": [
                    {
                        "severity": "SEVERITY_TOTAL",
                        "detectedAt": _ms(self.ACLED_TS),
                        "title": "Cable cut",
                        "description": "Red Sea",
                        "country": "Egypt",
                        "region": "North Africa",
                        "location": {"latitude": 30.0, "longitude": 31.0},
                    }
                ]
            },
        )

        events = await provider._fetch_from_worldmonitor(5)

        assert [e.source for e in events] == [
            "worldmonitor/acled",
            "worldmonitor/ucdp",
            "worldmonitor/cii",
            "worldmonitor/outages",
        ]
        acled, ucdp, cii, outage = events
        assert acled.event_type is GeopoliticalEventType.CONFLICT
        assert acled.severity is RiskSeverity.CRITICAL  # 150 fatalities > 100
        assert acled.title == "Battles"
        assert acled.region == "Donetsk"
        assert acled.countries == ["Ukraine"]
        assert acled.coordinates == (48.0, 37.8)
        assert acled.timestamp == self.ACLED_TS
        assert acled.confidence == 0.9
        assert ucdp.severity is RiskSeverity.HIGH  # 11 deaths > 10
        assert ucdp.title == "state-based conflict: Gov vs Rebels"
        assert ucdp.description == "report"
        assert ucdp.confidence == 0.85
        assert cii.event_type is GeopoliticalEventType.POLITICAL_UNREST
        assert cii.severity is RiskSeverity.CRITICAL  # score 85 >= 80
        assert cii.title == "Strategic risk: MENA"
        assert cii.description == "war, oil"
        assert cii.risk_score == 85.0
        assert outage.event_type is GeopoliticalEventType.INFRASTRUCTURE_OUTAGE
        assert outage.severity is RiskSeverity.CRITICAL  # "total" in severity text
        assert outage.region == "North Africa"
        assert outage.coordinates == (30.0, 31.0)

    @pytest.mark.parametrize(
        ("fatalities", "expected"),
        [
            (101, RiskSeverity.CRITICAL),
            (100, RiskSeverity.HIGH),
            (11, RiskSeverity.HIGH),
            (10, RiskSeverity.MEDIUM),
            (1, RiskSeverity.MEDIUM),
            (0, RiskSeverity.LOW),
            (None, RiskSeverity.LOW),
        ],
    )
    async def test_acled_severity_thresholds_are_strictly_greater_than(self, provider, http, fatalities, expected):
        http.route("list-acled-events", {"events": [{"country": "X", "fatalities": fatalities}]})
        events = await provider._fetch_from_worldmonitor(5)
        assert [e.severity for e in events] == [expected]

    @pytest.mark.parametrize(
        ("deaths", "expected"),
        [(101, RiskSeverity.CRITICAL), (50, RiskSeverity.HIGH), (3, RiskSeverity.MEDIUM), (0, RiskSeverity.LOW)],
    )
    async def test_ucdp_severity_follows_deaths(self, provider, http, deaths, expected):
        http.route("list-ucdp-events", {"events": [{"country": "X", "deathsBest": deaths}]})
        events = await provider._fetch_from_worldmonitor(5)
        assert [e.severity for e in events] == [expected]

    @pytest.mark.parametrize(
        ("row", "expected"),
        [
            ({"score": 80}, RiskSeverity.CRITICAL),
            ({"score": 79.9, "level": ""}, RiskSeverity.HIGH),
            ({"score": 10, "level": "SEVERITY_LEVEL_HIGH"}, RiskSeverity.HIGH),
            ({"score": 60}, RiskSeverity.HIGH),
            ({"score": 40}, RiskSeverity.MEDIUM),
            ({"score": 5, "level": "severity_level_medium"}, RiskSeverity.MEDIUM),
            ({"score": 39.9}, RiskSeverity.LOW),
            ({"score": None}, RiskSeverity.LOW),
        ],
    )
    async def test_composite_risk_severity_from_score_or_level(self, provider, http, row, expected):
        http.route("get-risk-scores", {"strategicRisks": [row]})
        events = await provider._fetch_from_worldmonitor(5)
        assert [e.severity for e in events] == [expected]

    @pytest.mark.parametrize(
        ("label", "expected"),
        [
            ("SEVERITY_TOTAL", RiskSeverity.CRITICAL),
            ("major", RiskSeverity.HIGH),
            ("partial", RiskSeverity.MEDIUM),
            ("", RiskSeverity.MEDIUM),
        ],
    )
    async def test_outage_severity_from_text(self, provider, http, label, expected):
        http.route("list-internet-outages", {"outages": [{"severity": label, "country": "Peru"}]})
        events = await provider._fetch_from_worldmonitor(5)
        assert [e.severity for e in events] == [expected]
        assert events[0].title == "Internet outage"  # default when the row has no title
        assert events[0].region == "Peru"  # region falls back to country

    async def test_missing_timestamp_and_location_degrade_without_dropping_the_event(self, provider, http):
        http.route("list-acled-events", {"events": [{"country": "", "location": {"latitude": None}}]})
        before = datetime.now(UTC)
        events = await provider._fetch_from_worldmonitor(5)
        after = datetime.now(UTC)
        assert len(events) == 1
        event = events[0]
        assert event.coordinates is None
        assert before <= event.timestamp <= after
        assert event.countries == []
        assert event.region == "Global"
        assert event.title == "Armed conflict"

    async def test_requests_use_the_configured_base_url_a_week_window_and_json_headers(self, provider, http):
        before_ms = _ms(datetime.now(UTC))
        await provider._fetch_from_worldmonitor(7)
        after_ms = _ms(datetime.now(UTC))

        assert http.urls() == [
            "http://wm.test/api/conflict/v1/list-acled-events",  # trailing slash stripped
            "http://wm.test/api/conflict/v1/list-ucdp-events",
            "http://wm.test/api/intelligence/v1/get-risk-scores",
            "http://wm.test/api/infrastructure/v1/list-internet-outages",
        ]
        week_ms = 7 * 24 * 3600 * 1000
        for request, page_size in zip(http.requests[:2] + http.requests[3:], ["50", "50", "25"], strict=True):
            start = int(request["params"]["start"])
            assert before_ms - week_ms <= start <= after_ms - week_ms
            assert str(request["params"]["page_size"]) == page_size
        assert http.requests[2]["params"] is None  # risk scores take no window
        kwargs = http.session_kwargs[0]
        assert kwargs["headers"]["Accept"] == "application/json"
        assert kwargs["headers"]["User-Agent"] == "HOPEFX-AI-Trading/1.0"
        assert kwargs["timeout"].total == 7

    async def test_an_http_error_skips_only_that_endpoint(self, provider, http):
        http.route("list-acled-events", {"events": []}, status=503)
        http.route("list-ucdp-events", {"events": [{"country": "Chad", "deathsBest": 2}]})
        http.route("get-risk-scores", {}, status=500)
        http.route("list-internet-outages", {}, status=429)
        events = await provider._fetch_from_worldmonitor(5)
        assert [e.source for e in events] == ["worldmonitor/ucdp"]

    async def test_a_transport_error_skips_only_that_endpoint(self, provider, http):
        http.route("list-acled-events", raises=aiohttp.ClientError("reset"))
        http.route("list-ucdp-events", raises=aiohttp.ClientError("reset"))
        http.route("get-risk-scores", {"strategicRisks": [{"score": 50, "region": "Asia"}]})
        http.route("list-internet-outages", raises=aiohttp.ClientError("reset"))
        events = await provider._fetch_from_worldmonitor(5)
        assert [e.source for e in events] == ["worldmonitor/cii"]

    async def test_all_endpoints_failing_gives_an_empty_list_not_an_exception(self, provider, http):
        for fragment in ("acled", "ucdp", "risk-scores", "outages"):
            http.route(fragment, status=500)
        assert await provider._fetch_from_worldmonitor(5) == []

    async def test_a_session_that_cannot_open_gives_an_empty_list(self, provider, http):
        http.fail_open = RuntimeError("no network namespace")
        assert await provider._fetch_from_worldmonitor(5) == []

    async def test_a_malformed_row_abandons_the_whole_fetch_rather_than_returning_a_partial_list(self, provider, http):
        # A non-numeric 'fatalities' raises ValueError (not ClientError) inside the session block, so the
        # outer handler returns [] — events already parsed from earlier endpoints are discarded too.
        http.route("list-acled-events", {"events": [{"country": "A", "fatalities": 1}]})
        http.route("list-ucdp-events", {"events": [{"country": "B", "deathsBest": "many"}]})
        assert await provider._fetch_from_worldmonitor(5) == []


# ── GDELT / ACLED / ReliefWeb fetchers ────────────────────────────────────────


class TestFetchFromGdelt:
    async def test_articles_become_political_unrest_events(self, provider, http):
        http.route(
            "api.gdeltproject.org",
            {
                "articles": [
                    {"title": "Gold jumps", "url": "http://x/1", "seendate": "20260102T030405Z", "domain": "x.com"},
                    {"title": "Odd date", "url": "http://x/2", "seendate": "not-a-date", "domain": "y.com"},
                ]
            },
        )
        before = datetime.now(UTC)
        events = await provider._fetch_events_from_gdelt()
        assert [e.title for e in events] == ["Gold jumps", "Odd date"]
        first, second = events
        assert first.timestamp == datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
        assert first.description == "Source: x.com | http://x/1"
        assert first.source == "GDELT"
        assert first.event_type is GeopoliticalEventType.POLITICAL_UNREST
        assert first.severity is RiskSeverity.MEDIUM
        assert second.timestamp >= before  # unparseable date falls back to now
        assert "timespan=1d" in http.urls()[0]

    async def test_no_articles_is_an_empty_list(self, provider, http):
        http.route("api.gdeltproject.org", {})
        assert await provider._fetch_events_from_gdelt() == []

    @pytest.mark.parametrize("status", [429, 500])
    async def test_http_errors_become_an_empty_list(self, provider, http, status):
        http.route("api.gdeltproject.org", {"articles": [{"title": "ignored"}]}, status=status)
        assert await provider._fetch_events_from_gdelt() == []

    async def test_timeout_budget_comes_from_configuration(self, http):
        p = GeopoliticalRiskProvider({"request_timeout": 3})
        http.route("api.gdeltproject.org", {"articles": []})
        await p._fetch_events_from_gdelt()
        assert http.session_kwargs[0]["timeout"].total == 3


class TestFetchFromAcled:
    async def test_without_credentials_no_request_is_made(self, provider, http):
        assert await provider._fetch_events_from_acled() == []
        assert http.requests == []

    async def test_only_one_of_the_two_credentials_is_still_no_request(self, provider, http, monkeypatch):
        monkeypatch.setenv("ACLED_API_KEY", "k")
        assert await provider._fetch_events_from_acled() == []
        assert http.requests == []

    @pytest.mark.parametrize(
        ("fatalities", "expected"),
        [
            (250, RiskSeverity.CRITICAL),
            (20, RiskSeverity.HIGH),
            (2, RiskSeverity.MEDIUM),
            (0, RiskSeverity.LOW),
            ("", RiskSeverity.LOW),
        ],
    )
    async def test_rows_become_conflict_events_with_fatality_severity(
        self, provider, http, monkeypatch, fatalities, expected
    ):
        monkeypatch.setenv("ACLED_API_KEY", "k")
        monkeypatch.setenv("ACLED_EMAIL", "ops@example.invalid")
        http.route(
            "api.acleddata.com",
            {
                "data": [
                    {
                        "event_date": "2026-02-03",
                        "event_type": "Riots",
                        "location": "Khartoum",
                        "country": "Sudan",
                        "notes": "n" * 600,
                        "fatalities": fatalities,
                    }
                ]
            },
        )
        events = await provider._fetch_events_from_acled(9)
        assert len(events) == 1
        event = events[0]
        assert event.severity is expected
        assert event.title == "Riots in Khartoum"
        assert event.timestamp == datetime(2026, 2, 3, tzinfo=UTC)
        assert event.countries == ["Sudan"]
        assert event.region == "Sudan"
        assert len(event.description) == 500  # truncated
        assert event.source == "ACLED"
        url = http.urls()[0]
        assert "key=k" in url and "email=ops@example.invalid" in url
        assert http.session_kwargs[0]["timeout"].total == 9

    async def test_bad_date_and_missing_fields_still_yield_an_event(self, provider, http, monkeypatch):
        monkeypatch.setenv("ACLED_API_KEY", "k")
        monkeypatch.setenv("ACLED_EMAIL", "e")
        http.route("api.acleddata.com", {"data": [{"event_date": "yesterday"}]})
        before = datetime.now(UTC)
        events = await provider._fetch_events_from_acled()
        assert len(events) == 1
        assert events[0].timestamp >= before
        assert events[0].title == "Event in Unknown"
        assert events[0].countries == []
        assert events[0].description == ""

    async def test_http_error_becomes_an_empty_list(self, provider, http, monkeypatch):
        monkeypatch.setenv("ACLED_API_KEY", "k")
        monkeypatch.setenv("ACLED_EMAIL", "e")
        http.route("api.acleddata.com", {"data": [{"event_date": "2026-01-01"}]}, status=401)
        assert await provider._fetch_events_from_acled() == []


class TestFetchFromReliefWeb:
    async def test_reports_become_events_with_country_names(self, provider, http):
        http.route(
            "api.reliefweb.int",
            {
                "data": [
                    {
                        "fields": {
                            "title": "Flood response",
                            "date": {"created": "2026-04-05T06:07:08Z"},
                            "country": [{"name": "Chad"}, {"name": "Niger"}, "junk"],
                        }
                    },
                    {"fields": {"date": {"created": "garbage"}}},
                    {},
                ]
            },
        )
        before = datetime.now(UTC)
        events = await provider._fetch_events_from_reliefweb(4)
        assert len(events) == 3
        flood, no_title, empty = events
        assert flood.title == "Flood response"
        assert flood.countries == ["Chad", "Niger"]
        assert flood.region == "Chad, Niger"
        assert flood.timestamp == datetime(2026, 4, 5, 6, 7, 8, tzinfo=UTC)
        assert flood.source == "ReliefWeb"
        assert no_title.title == "Untitled"
        assert no_title.region == "Global"
        assert no_title.timestamp >= before
        assert empty.title == "Untitled"
        assert http.session_kwargs[0]["timeout"].total == 4

    async def test_http_error_becomes_an_empty_list(self, provider, http):
        http.route("api.reliefweb.int", {"data": [{"fields": {"title": "x"}}]}, status=503)
        assert await provider._fetch_events_from_reliefweb() == []


# ── Source cascade ────────────────────────────────────────────────────────────


class _Sources:
    """Replaces the four sibling fetchers so the cascade is tested on its own."""

    def __init__(self, provider: GeopoliticalRiskProvider, **results):
        self.calls: list[str] = []
        for name in ("worldmonitor", "gdelt", "acled", "reliefweb"):
            setattr(provider, self._attr(name), self._make(name, results.get(name, [])))

    @staticmethod
    def _attr(name: str) -> str:
        return {
            "worldmonitor": "_fetch_from_worldmonitor",
            "gdelt": "_fetch_events_from_gdelt",
            "acled": "_fetch_events_from_acled",
            "reliefweb": "_fetch_events_from_reliefweb",
        }[name]

    def _make(self, name: str, result):
        async def fetch(*args, **kwargs):
            self.calls.append(name)
            return list(result)

        return fetch


class TestSourceCascade:
    async def test_kill_switch_returns_nothing_and_contacts_nobody(self, provider, monkeypatch):
        sources = _Sources(provider, worldmonitor=[_ev()])
        monkeypatch.setenv("ENABLE_GEOPOLITICAL_RISK", "false")
        assert await provider._fetch_events_from_source() == []
        assert sources.calls == []

    @pytest.mark.parametrize("value", ["0", "no", "FALSE"])
    async def test_kill_switch_spellings(self, provider, monkeypatch, value):
        sources = _Sources(provider, worldmonitor=[_ev()])
        monkeypatch.setenv("ENABLE_GEOPOLITICAL_RISK", value)
        assert await provider._fetch_events_from_source() == []
        assert sources.calls == []

    async def test_first_source_wins_and_later_ones_are_not_asked(self, provider):
        event = _ev(source="worldmonitor/acled")
        sources = _Sources(provider, worldmonitor=[event], gdelt=[_ev()])
        provider._source_failures["worldmonitor"] = 4
        assert await provider._fetch_events_from_source() == [event]
        assert sources.calls == ["worldmonitor"]
        assert provider._source_failures["worldmonitor"] == 0

    @pytest.mark.parametrize(
        ("results", "expected_calls", "winner"),
        [
            ({"gdelt": ["g"]}, ["worldmonitor", "gdelt"], "gdelt"),
            ({"acled": ["a"]}, ["worldmonitor", "gdelt", "acled"], "acled"),
            ({"reliefweb": ["r"]}, ["worldmonitor", "gdelt", "acled", "reliefweb"], "reliefweb"),
        ],
    )
    async def test_falls_through_in_documented_order(self, provider, results, expected_calls, winner):
        events = {k: [_ev(title=v[0])] for k, v in results.items()}
        sources = _Sources(provider, **events)
        for name in ("worldmonitor", "gdelt", "acled", "reliefweb"):
            provider._source_failures[name] = 3  # earlier outage; the winner must be cleared, others counted on
        out = await provider._fetch_events_from_source()
        assert sources.calls == expected_calls
        assert [e.title for e in out] == [results[winner][0]]
        assert provider._source_failures[winner] == 0
        for name in expected_calls[:-1]:
            assert provider._source_failures[name] == 4  # asked before the winner and came back empty
        for name in {"worldmonitor", "gdelt", "acled", "reliefweb"} - set(expected_calls):
            assert provider._source_failures[name] == 3  # never asked, untouched

    async def test_all_sources_empty_serves_a_fresh_enough_stale_cache(self, provider, caplog):
        cached = [_ev(title="cached")]
        provider._cache["events"] = cached
        provider._cache_timestamp = datetime.now(UTC) - timedelta(seconds=120)
        _Sources(provider)
        with caplog.at_level(logging.WARNING, logger=LOGGER):
            out = await provider._fetch_events_from_source()
        assert out == cached
        assert any("serving 1 stale cached events" in r.getMessage() for r in caplog.records)
        assert provider._all_sources_warned is False  # stale cache is not the "all down" state

    async def test_a_cache_older_than_the_limit_is_not_served(self, caplog):
        p = GeopoliticalRiskProvider({"stale_cache_max_age_s": 60})
        p._cache["events"] = [_ev(title="too old")]
        p._cache_timestamp = datetime.now(UTC) - timedelta(seconds=61)
        _Sources(p)
        with caplog.at_level(logging.WARNING, logger=LOGGER):
            out = await p._fetch_events_from_source()
        assert {e.source for e in out} == {"static_fallback"}
        assert any("Stale cache too old" in r.getMessage() for r in caplog.records)

    async def test_everything_down_returns_the_static_baseline_and_warns_once(self, provider, caplog):
        _Sources(provider)
        with caplog.at_level(logging.DEBUG, logger=LOGGER):
            first = await provider._fetch_events_from_source()
            warnings_after_first = [r for r in caplog.records if r.levelno == logging.WARNING]
            second = await provider._fetch_events_from_source()
            warnings_after_second = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(first) == 9
        assert {e.source for e in first} == {"static_fallback"}
        assert len(second) == 9
        assert len(warnings_after_first) == 1
        assert "Failed sources: worldmonitor (consecutive_failures=1), gdelt" in warnings_after_first[0].getMessage()
        assert len(warnings_after_second) == 1  # suppressed the second time
        assert any("warning suppressed" in r.getMessage() for r in caplog.records)
        assert provider._source_failures == {"worldmonitor": 2, "gdelt": 2, "acled": 2, "reliefweb": 2}

    async def test_in_production_the_all_down_message_is_critical(self, provider, monkeypatch, caplog):
        monkeypatch.setenv("APP_ENV", "production")
        _Sources(provider)
        with caplog.at_level(logging.WARNING, logger=LOGGER):
            await provider._fetch_events_from_source()
        levels = [r.levelno for r in caplog.records if "data sources unavailable" in r.getMessage()]
        assert levels == [logging.CRITICAL]

    async def test_static_fallback_events_are_enriched_like_live_ones(self, provider):
        events = provider._get_static_fallback_events()
        assert len(events) == 9
        assert all(e.source == "static_fallback" for e in events)
        assert all(e.gold_impact is not None for e in events)
        assert all(e.affected_currencies for e in events)
        assert all(0 < e.risk_score <= 100 for e in events)


# ── Cache refresh, polling, lifecycle ─────────────────────────────────────────


class TestRefreshCache:
    async def test_is_skipped_in_ci_without_fetching(self, provider, monkeypatch):
        monkeypatch.setenv("HOPEFX_CI", "1")
        sources = _Sources(provider, worldmonitor=[_ev()])
        await provider._refresh_cache()
        assert sources.calls == []
        assert provider._cache == {}

    @pytest.mark.parametrize("env", ["testing", "test", "CI"])
    async def test_is_skipped_for_test_environments(self, provider, monkeypatch, env):
        monkeypatch.setenv("ENVIRONMENT", env)
        sources = _Sources(provider, worldmonitor=[_ev()])
        await provider._refresh_cache()
        assert sources.calls == []
        assert provider._cache == {}

    async def test_live_events_are_scored_cached_and_reset_failure_state(self, provider):
        live = _ev(
            severity=RiskSeverity.HIGH,
            countries=["Iran"],
            title="military strike and escalation",
            source="worldmonitor/acled",
            confidence=1.0,
        )
        _Sources(provider, worldmonitor=[live])
        provider._all_sources_warned = True
        provider._source_failures["worldmonitor"] = 3
        before = datetime.now(UTC)

        await provider._refresh_cache()

        assert provider._cache["events"] == [live]
        assert provider._cache_timestamp is not None and provider._cache_timestamp >= before
        assert live.gold_impact is GoldImpact.STRONGLY_BULLISH
        assert live.risk_score == 85.0  # (60 high + 15 conflict + 10 gold-sensitive region) * confidence 1.0
        assert sorted(live.affected_currencies) == ["CHF", "USD"]
        assert provider._all_sources_warned is False
        assert provider._source_failures["worldmonitor"] == 0
        assert provider.event_history == [live]

    async def test_a_static_only_result_does_not_overwrite_a_live_cache(self, provider):
        live = _ev(title="live", source="worldmonitor/ucdp")
        provider._cache["events"] = [live]
        # older than stale_cache_max_age_s (3600) so the cascade falls through to the static baseline
        provider._cache_timestamp = datetime.now(UTC) - timedelta(hours=2)
        stamp = provider._cache_timestamp
        _Sources(provider)  # everything down → static fallback

        await provider._refresh_cache()

        assert provider._cache["events"] == [live]
        assert provider._cache_timestamp == stamp
        assert len(provider.event_history) == 9  # history still records what was served

    async def test_serving_the_stale_cache_does_not_make_it_fresh(self, provider):
        """Regression (2026-12-07): serving the stale cache re-stamped it now(), so its age never grew."""
        live = _ev(title="live", source="worldmonitor/ucdp")
        provider._cache["events"] = [live]
        provider._cache_timestamp = datetime.now(UTC) - timedelta(minutes=30)
        stamp = provider._cache_timestamp
        _Sources(provider)

        await provider._refresh_cache()

        assert provider._cache_timestamp == stamp

    async def test_serving_the_stale_cache_is_not_a_recovery(self, provider):
        live = _ev(title="live", source="worldmonitor/ucdp")
        provider._cache["events"] = [live]
        provider._cache_timestamp = datetime.now(UTC) - timedelta(minutes=30)
        provider._all_sources_warned = True
        _Sources(provider)

        await provider._refresh_cache()

        assert provider._all_sources_warned is True  # still down: no "sources recovered"
        assert provider._source_failures["worldmonitor"] == 1
        assert provider.event_history == []  # the stale events are not recorded again as new

    async def test_the_stale_cache_ages_past_its_limit_across_polls(self, provider):
        live = _ev(title="live", source="worldmonitor/ucdp")
        provider._cache["events"] = [live]
        provider._cache_timestamp = datetime.now(UTC) - timedelta(minutes=50)
        _Sources(provider)

        stamp = provider._cache_timestamp
        await provider._refresh_cache()  # 50 min: still served from the stale cache
        assert provider._cache_timestamp == stamp
        provider._cache_timestamp -= timedelta(minutes=20)  # time passes; the age is not reset
        await provider._refresh_cache()  # 70 min > 60 min limit: falls through to the static baseline

        assessment = await provider.get_risk_assessment()
        assert assessment.data_available is False
        assert "stale limit" in assessment.unavailable_reason

    async def test_one_refresh_serving_stale_does_not_mark_an_overlapping_live_refresh_stale(self, provider):
        """Regression (2026-12-07, review of PR 421): "served stale" was one flag on the provider.

        A refresh that got live events while another refresh fell back to the stale cache read the
        other's flag, treated its own live result as stale, and neither stamped the cache nor reset
        the recovery state.
        """
        import asyncio

        old = _ev(title="old", source="worldmonitor/ucdp")
        fresh = _ev(title="fresh", source="reliefweb")
        provider._cache["events"] = [old]
        provider._cache_timestamp = datetime.now(UTC) - timedelta(minutes=30)
        stamp = provider._cache_timestamp
        provider._all_sources_warned = True
        _Sources(provider)
        gate = asyncio.Event()
        calls = 0

        async def reliefweb(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:  # the first refresh: live, but slow
                await gate.wait()
                return [fresh]
            return []  # the second refresh: every source down -> stale cache

        provider._fetch_events_from_reliefweb = reliefweb

        slow_live = asyncio.create_task(provider._refresh_cache())
        await asyncio.sleep(0)  # let it reach the slow source
        await provider._refresh_cache()  # overlaps: serves the stale cache
        assert provider._cache_timestamp == stamp
        gate.set()
        await slow_live

        assert [e.title for e in provider._cache["events"]] == ["fresh"]
        assert provider._cache_timestamp > stamp
        assert provider._all_sources_warned is False

    async def test_a_static_only_result_seeds_an_empty_cache_without_a_timestamp(self, provider):
        _Sources(provider)
        await provider._refresh_cache()
        assert len(provider._cache["events"]) == 9
        assert provider._cache_timestamp is None
        assert provider._is_cache_valid() is False

    async def test_history_keeps_only_the_last_seven_days(self, provider):
        old = _ev(title="old", timestamp=datetime.now(UTC) - timedelta(days=8))
        provider.event_history = [old]
        fresh = _ev(title="fresh", source="worldmonitor/cii")
        _Sources(provider, worldmonitor=[fresh])
        await provider._refresh_cache()
        assert [e.title for e in provider.event_history] == ["fresh"]

    async def test_a_fetch_failure_is_logged_and_leaves_the_cache_alone(self, provider, caplog):
        provider._cache["events"] = [_ev(title="kept")]

        async def boom():
            raise RuntimeError("source exploded")

        provider._fetch_events_from_source = boom  # the collaborator, not the method under test
        with caplog.at_level(logging.ERROR, logger=LOGGER):
            await provider._refresh_cache()
        assert [e.title for e in provider._cache["events"]] == ["kept"]
        assert any("cache refresh failed: source exploded" in r.getMessage() for r in caplog.records)


class TestGetCurrentEvents:
    async def test_force_refresh_bypasses_a_valid_cache(self, provider):
        provider._cache["events"] = [_ev(title="stale")]
        provider._cache_timestamp = datetime.now(UTC)
        _Sources(provider, worldmonitor=[_ev(title="fresh", source="worldmonitor/cii")])
        assert [e.title for e in await provider.get_current_events(force_refresh=True)] == ["fresh"]

    async def test_a_valid_cache_is_served_without_fetching(self, provider):
        provider._cache["events"] = [_ev(title="cached")]
        provider._cache_timestamp = datetime.now(UTC)
        sources = _Sources(provider, worldmonitor=[_ev(title="never")])
        assert [e.title for e in await provider.get_current_events()] == ["cached"]
        assert sources.calls == []

    async def test_an_expired_cache_is_refreshed(self, provider):
        provider._cache["events"] = [_ev(title="old")]
        provider._cache_timestamp = datetime.now(UTC) - timedelta(seconds=provider.cache_ttl + 1)
        _Sources(provider, worldmonitor=[_ev(title="new", source="worldmonitor/cii")])
        assert [e.title for e in await provider.get_current_events()] == ["new"]

    async def test_in_ci_an_expired_cache_is_returned_as_is(self, provider, monkeypatch):
        monkeypatch.setenv("HOPEFX_CI", "1")
        provider._cache["events"] = [_ev(title="old")]
        sources = _Sources(provider, worldmonitor=[_ev(title="never")])
        assert [e.title for e in await provider.get_current_events()] == ["old"]
        assert sources.calls == []


class TestNothingMeasuredIsNoSignal:
    """Regression (2026-12-07): with every source down the provider scored the hard-coded static baseline as
    live and answered BUY / strongly_bullish / risk 100 / confidence ~1.0.  Nothing measured is no direction."""

    @staticmethod
    def _assert_no_direction(signal):
        assert signal["direction"] not in ("BUY", "SELL")
        assert signal["direction"] == "HOLD"
        assert signal["strength"] == 0.0 and signal["confidence"] == 0.0
        assert signal["risk_score"] is None
        assert signal["gold_outlook"] == "unknown"
        assert signal["data_available"] is False
        assert signal["unavailable_reason"]
        assert signal["key_regions"] == [] and signal["active_conflicts"] == 0

    async def test_all_sources_down_gives_neither_buy_nor_sell(self, provider):
        _Sources(provider)  # every live source down -> static baseline only
        signal = await provider.get_gold_trading_signal()
        self._assert_no_direction(signal)
        assert "static baseline" in signal["unavailable_reason"]
        assert all(e.source == "static_fallback" for e in provider._cache["events"])  # still held for display

    async def test_all_sources_down_via_the_module_helper(self, provider, monkeypatch):
        monkeypatch.setattr(geo, "_geopolitical_provider", provider)
        _Sources(provider)
        signal = await geo.get_gold_geopolitical_signal()
        self._assert_no_direction(signal)
        assert signal["direction"] == "HOLD"

    async def test_the_kill_switch_gives_no_direction(self, provider, monkeypatch):
        monkeypatch.setenv("ENABLE_GEOPOLITICAL_RISK", "false")
        signal = await provider.get_gold_trading_signal()
        self._assert_no_direction(signal)
        assert "no geopolitical events were measured" in signal["unavailable_reason"]

    async def test_a_live_cache_past_the_stale_limit_gives_no_direction(self, provider):
        provider._cache["events"] = [
            _ev(source="worldmonitor/acled", gold_impact=GoldImpact.STRONGLY_BULLISH, risk_score=90.0)
        ]
        provider._cache_timestamp = datetime.now(UTC) - timedelta(hours=2)
        _Sources(provider)
        signal = await provider.get_gold_trading_signal()
        self._assert_no_direction(signal)
        assert "stale limit" in signal["unavailable_reason"]

    async def test_the_assessment_says_it_measured_nothing(self, provider):
        _Sources(provider)
        assessment = await provider.get_risk_assessment()
        assert assessment.gold_outlook is GoldImpact.UNKNOWN
        assert assessment.global_risk_score is None
        assert assessment.key_events == [] and assessment.high_risk_regions == []
        d = assessment.to_dict()
        assert d["data_available"] is False and d["global_risk_score"] is None and d["gold_outlook"] == "unknown"
        assert d["trading_recommendations"][0].startswith("GEOPOLITICAL DATA UNAVAILABLE")
        assert not any("long XAU/USD" in r or "LOW RISK" in r for r in d["trading_recommendations"])

    async def test_an_unknown_assessment_from_elsewhere_still_holds(self, provider, monkeypatch):
        unknown = GeopoliticalRiskAssessment(
            global_risk_score=None,
            gold_outlook=GoldImpact.UNKNOWN,
            active_conflicts=0,
            sanctions_count=0,
            hotspots=0,
            high_risk_regions=[],
            key_events=[],
            country_risks={},
            trading_recommendations=[],
        )

        async def assess():
            return unknown

        monkeypatch.setattr(provider, "get_risk_assessment", assess)
        signal = await provider.get_gold_trading_signal()
        self._assert_no_direction(signal)
        assert signal["unavailable_reason"] == "geopolitical outlook unknown"

    async def test_live_events_still_give_a_measured_signal(self, provider):
        provider._cache["events"] = [
            _ev(source="worldmonitor/acled", gold_impact=GoldImpact.STRONGLY_BULLISH, risk_score=90.0),
            _ev(title="baseline", source="static_fallback", gold_impact=GoldImpact.BEARISH, risk_score=5.0),
        ]
        provider._cache_timestamp = datetime.now(UTC)
        signal = await provider.get_gold_trading_signal()
        assert signal["data_available"] is True and signal["unavailable_reason"] is None
        assert signal["direction"] == "BUY"
        assessment = await provider.get_risk_assessment()
        assert [e.title for e in assessment.key_events] == ["t"]  # the static baseline is not scored as live


class TestLifecycleAndPollLoop:
    async def test_start_is_idempotent_and_stop_cancels_the_task(self, provider):
        await provider.start()
        task = provider._poll_task
        assert provider._running is True and task is not None
        await provider.start()
        assert provider._poll_task is task
        await provider.stop()
        assert provider._running is False
        assert provider._poll_task is None
        assert task.done()

    async def test_stop_without_start_is_harmless(self, provider):
        await provider.stop()
        assert provider._running is False and provider._poll_task is None

    async def test_poll_loop_staggers_refreshes_and_sleeps_the_remaining_interval(self, monkeypatch):
        p = GeopoliticalRiskProvider({"poll_interval": 300})
        sleeps: list[float] = []
        refreshes: list[int] = []

        async def fake_sleep(seconds):
            sleeps.append(seconds)
            if len(sleeps) == 3:
                p._running = False

        async def fake_refresh():
            refreshes.append(1)
            if len(refreshes) == 1:
                raise RuntimeError("transient")  # must not kill the loop

        monkeypatch.setattr(asyncio, "sleep", fake_sleep)
        monkeypatch.setattr(p, "_refresh_cache", fake_refresh)
        p._running = True

        await p._poll_loop()

        assert sleeps[0] == 10  # startup stagger
        assert len(refreshes) == 2  # the error in the first refresh did not stop the second
        assert all(299 < s <= 300 for s in sleeps[1:])

    async def test_poll_loop_never_sleeps_less_than_one_second(self, monkeypatch):
        p = GeopoliticalRiskProvider({"poll_interval": 0.1})
        sleeps: list[float] = []

        async def fake_sleep(seconds):
            sleeps.append(seconds)
            if len(sleeps) == 2:
                p._running = False

        async def fake_refresh():
            return None

        monkeypatch.setattr(asyncio, "sleep", fake_sleep)
        monkeypatch.setattr(p, "_refresh_cache", fake_refresh)
        p._running = True
        await p._poll_loop()
        assert sleeps[1] == 1.0

    async def test_poll_loop_exits_on_cancellation_inside_a_refresh(self, monkeypatch):
        p = GeopoliticalRiskProvider()

        async def fake_sleep(seconds):
            return None

        async def cancelled_refresh():
            raise asyncio.CancelledError

        monkeypatch.setattr(asyncio, "sleep", fake_sleep)
        monkeypatch.setattr(p, "_refresh_cache", cancelled_refresh)
        p._running = True
        await p._poll_loop()  # returns instead of raising or spinning
        assert p._running is True  # stop() owns that flag, the loop only ends


# ── Assessment helpers ────────────────────────────────────────────────────────


class TestParseGeoJsonEdgeCases:
    def test_countries_accept_a_list_or_a_comma_string(self, provider):
        feats = [
            {"properties": {"countries": [" Iran ", "", "Iraq"]}},
            {"properties": {"country": "Syria, Lebanon ,"}},
        ]
        parsed = provider._parse_geojson_features(feats, "conflicts")
        assert parsed[0].countries == ["Iran", "Iraq"]
        assert parsed[1].countries == ["Syria", "Lebanon"]

    def test_point_coordinates_are_swapped_to_lat_lon(self, provider):
        feats = [{"properties": {}, "geometry": {"type": "Point", "coordinates": [44.4, 33.3]}}]
        assert provider._parse_geojson_features(feats, "hotspots")[0].coordinates == (33.3, 44.4)

    def test_confidence_is_clamped_to_unit_interval(self, provider):
        feats = [{"properties": {"confidence": 7}}, {"properties": {"quality": -3}}]
        parsed = provider._parse_geojson_features(feats, "sanctions")
        assert [p.confidence for p in parsed] == [1.0, 0.0]  # 7 -> 1.0; -3 is truthy, used, then clamped

    def test_a_malformed_feature_is_skipped_not_fatal(self, provider):
        feats = [{"properties": {"confidence": "high"}}, {"properties": {"title": "ok"}}]
        parsed = provider._parse_geojson_features(feats, "conflicts")
        assert [p.title for p in parsed] == ["ok"]

    def test_unknown_layer_defaults_to_hotspot(self, provider):
        parsed = provider._parse_geojson_features([{"properties": {}}], "no-such-layer")
        assert parsed[0].event_type is GeopoliticalEventType.HOTSPOT

    def test_naive_timestamps_are_made_utc_and_garbage_falls_back_to_now(self, provider):
        feats = [
            {"properties": {"date": "2026-05-06T07:08:09"}},
            {"properties": {"date": "garbage"}},
        ]
        before = datetime.now(UTC)
        parsed = provider._parse_geojson_features(feats, "conflicts")
        assert parsed[0].timestamp == datetime(2026, 5, 6, 7, 8, 9, tzinfo=UTC)
        assert parsed[1].timestamp >= before


class TestAssessmentHelpers:
    def test_affected_currencies_for_mapped_countries_without_severity(self, provider):
        event = _ev(severity=RiskSeverity.LOW, countries=["Japan", "Atlantis"])
        assert provider._get_affected_currencies(event) == ["JPY"]

    def test_critical_and_high_events_add_the_safe_haven_pair_once(self, provider):
        for severity in (RiskSeverity.CRITICAL, RiskSeverity.HIGH):
            event = _ev(severity=severity, countries=["United States", "Switzerland"])
            assert sorted(provider._get_affected_currencies(event)) == ["CHF", "USD"]

    def test_global_risk_of_no_events_is_the_documented_floor(self, provider):
        assert provider._calculate_global_risk([]) == 20.0

    def test_global_risk_is_the_score_for_one_event_plus_a_severity_boost(self, provider):
        assert provider._calculate_global_risk([_ev(risk_score=40.0, severity=RiskSeverity.MEDIUM)]) == 40.0
        assert provider._calculate_global_risk([_ev(risk_score=90.0, severity=RiskSeverity.CRITICAL)]) == 95.0

    def test_global_risk_uses_sublinear_scaling_and_is_capped_at_100(self, provider):
        # 4 events of 50: 200 / 4**0.7 = 75.78..., no critical events.
        four = [_ev(risk_score=50.0) for _ in range(4)]
        assert provider._calculate_global_risk(four) == pytest.approx(200 / 4**0.7)
        capped = [_ev(risk_score=100.0, severity=RiskSeverity.CRITICAL) for _ in range(5)]
        assert provider._calculate_global_risk(capped) == 100

    def test_the_critical_boost_is_capped_at_25(self, provider):
        events = [_ev(risk_score=0.0, severity=RiskSeverity.HIGH) for _ in range(9)]
        assert provider._calculate_global_risk(events) == 25.0

    @pytest.mark.parametrize(
        ("impacts", "risk", "expected"),
        [
            ([], 99, GoldImpact.NEUTRAL),
            ([GoldImpact.NEUTRAL], 70, GoldImpact.STRONGLY_BULLISH),
            ([GoldImpact.BULLISH, GoldImpact.BEARISH, GoldImpact.BULLISH], 50, GoldImpact.BULLISH),
            ([GoldImpact.BULLISH] * 3 + [GoldImpact.STRONGLY_BEARISH], 10, GoldImpact.STRONGLY_BULLISH),
            ([GoldImpact.BULLISH] * 2 + [GoldImpact.BEARISH], 10, GoldImpact.BULLISH),
            ([GoldImpact.BULLISH, GoldImpact.STRONGLY_BEARISH, GoldImpact.BEARISH], 10, GoldImpact.BEARISH),
            ([GoldImpact.BULLISH, GoldImpact.BEARISH], 10, GoldImpact.NEUTRAL),
            ([GoldImpact.NEUTRAL, GoldImpact.NEUTRAL], 60, GoldImpact.NEUTRAL),
        ],
    )
    def test_gold_outlook_decision_table(self, provider, impacts, risk, expected):
        events = [_ev(gold_impact=i) for i in impacts]
        assert provider._determine_gold_outlook(events, risk) is expected

    def test_high_risk_regions_are_ranked_summed_filtered_and_limited_to_five(self, provider):
        events = [
            _ev(region="A", risk_score=20.0),
            _ev(region="A", risk_score=20.0),  # A totals 40
            _ev(region="B", risk_score=90.0),
            _ev(region="C", risk_score=29.0),  # below the 30 floor
            *[_ev(region=f"R{i}", risk_score=31.0 + i) for i in range(5)],
        ]
        regions = provider._identify_high_risk_regions(events)
        assert regions == ["B", "A", "R4", "R3", "R2"]  # A sums to 40, ahead of R4's 35
        assert "C" not in regions and "R1" not in regions  # R1 is sixth

    def test_country_risks_average_scores_and_map_iso_codes(self, provider):
        events = [
            _ev(countries=["Iran", "Narnia"], risk_score=60.0, event_type=GeopoliticalEventType.CONFLICT),
            _ev(countries=["Iran"], risk_score=80.0, event_type=GeopoliticalEventType.SANCTIONS),
        ]
        risks = provider._get_country_risks(events)
        assert set(risks) == {"Iran", "Narnia"}
        iran = risks["Iran"]
        assert isinstance(iran, CountryRisk)
        assert iran.country_code == "IR"
        assert iran.instability_index == 70.0
        assert sorted(iran.risk_factors) == ["conflict", "sanctions"]
        assert risks["Narnia"].country_code == "NA"  # unknown → first two letters
        assert risks["Narnia"].instability_index == 60.0

    def test_recommendations_for_a_quiet_world(self, provider):
        recs = provider._generate_trading_recommendations([], 10.0, GoldImpact.NEUTRAL)
        assert recs == ["LOW RISK: Geopolitical environment relatively stable"]

    def test_recommendations_for_high_risk_with_conflicts_and_sanctions(self, provider):
        events = [
            _ev(event_type=GeopoliticalEventType.CONFLICT, region="Levant"),
            _ev(event_type=GeopoliticalEventType.SANCTIONS, countries=["Russia"]),
        ]
        recs = provider._generate_trading_recommendations(events, 80.0, GoldImpact.STRONGLY_BULLISH)
        assert recs[0].startswith("HIGH ALERT")
        assert recs[1].startswith("Reduce exposure")
        assert recs[2].startswith("GOLD BULLISH")
        assert "Active conflicts in Levant - Monitor for escalation" in recs
        assert "Sanctions affecting Russia - Watch commodity flows" in recs

    @pytest.mark.parametrize(
        ("risk", "outlook", "first", "second"),
        [
            (55.0, GoldImpact.BULLISH, "MODERATE RISK", "GOLD POSITIVE"),
            (10.0, GoldImpact.BEARISH, "LOW RISK", "GOLD CAUTIOUS"),
        ],
    )
    def test_recommendations_for_moderate_and_cautious_cases(self, provider, risk, outlook, first, second):
        recs = provider._generate_trading_recommendations([], risk, outlook)
        assert recs[0].startswith(first)
        assert recs[1].startswith(second)
        assert len(recs) == 2

    @pytest.mark.parametrize(
        ("events", "outlook", "risk", "expected"),
        [
            (0, GoldImpact.NEUTRAL, 0.0, 0.5),
            (3, GoldImpact.NEUTRAL, 0.0, 0.6),
            (5, GoldImpact.NEUTRAL, 0.0, 0.7),
            (3, GoldImpact.BULLISH, 59.9, 0.7),
            (3, GoldImpact.BEARISH, 60.0, 0.8),
            (5, GoldImpact.STRONGLY_BEARISH, 10.0, 0.9),
            (5, GoldImpact.STRONGLY_BULLISH, 70.0, 1.0),
        ],
    )
    def test_signal_confidence_adds_up_and_is_capped(self, provider, events, outlook, risk, expected):
        assessment = GeopoliticalRiskAssessment(
            global_risk_score=risk,
            gold_outlook=outlook,
            active_conflicts=0,
            sanctions_count=0,
            hotspots=0,
            high_risk_regions=[],
            key_events=[_ev() for _ in range(events)],
            country_risks={},
            trading_recommendations=[],
        )
        assert provider._calculate_signal_confidence(assessment) == pytest.approx(expected)

    @pytest.mark.parametrize(
        ("outlook", "direction", "strength"),
        [
            (GoldImpact.BULLISH, "BUY", 0.7),
            (GoldImpact.NEUTRAL, "HOLD", 0.5),
            (GoldImpact.BEARISH, "SELL", 0.7),
        ],
    )
    async def test_trading_signal_maps_every_outlook(self, provider, monkeypatch, outlook, direction, strength):
        assessment = GeopoliticalRiskAssessment(
            global_risk_score=40.0,
            gold_outlook=outlook,
            active_conflicts=0,
            sanctions_count=0,
            hotspots=0,
            high_risk_regions=["Z"],
            key_events=[],
            country_risks={},
            trading_recommendations=["r"],
        )

        async def fixed():
            return assessment

        monkeypatch.setattr(provider, "get_risk_assessment", fixed)
        signal = await provider.get_gold_trading_signal()
        assert signal["symbol"] == "XAUUSD"
        assert signal["direction"] == direction
        assert signal["strength"] == strength
        assert signal["gold_outlook"] == outlook.value

    async def test_risk_assessment_counts_event_types_and_truncates_key_events(self, provider, monkeypatch):
        events = (
            [
                _ev(event_type=GeopoliticalEventType.CONFLICT, risk_score=50.0, region="A", countries=["Iran"])
                for _ in range(12)
            ]
            + [_ev(event_type=GeopoliticalEventType.SANCTIONS, risk_score=20.0, region="B")]
            + [_ev(event_type=GeopoliticalEventType.HOTSPOT, risk_score=20.0, region="C")] * 2
        )

        async def current(force_refresh=False):
            return events

        monkeypatch.setattr(provider, "get_current_events", current)
        assessment = await provider.get_risk_assessment()
        assert assessment.active_conflicts == 12
        assert assessment.sanctions_count == 1
        assert assessment.hotspots == 2
        assert len(assessment.key_events) == 10
        assert assessment.high_risk_regions[0] == "A"
        assert "Iran" in assessment.country_risks

    def test_cache_validity_expires_after_the_ttl(self, provider):
        provider._cache_timestamp = datetime.now(UTC) - timedelta(seconds=provider.cache_ttl - 5)
        assert provider._is_cache_valid() is True
        provider._cache_timestamp = datetime.now(UTC) - timedelta(seconds=provider.cache_ttl + 5)
        assert provider._is_cache_valid() is False


# ── World Monitor URL builder ─────────────────────────────────────────────────


class TestWorldMonitorIntegration:
    def test_reproduces_the_documented_example_url_exactly(self):
        url = WorldMonitorIntegration().build_monitor_url(
            view="mena",
            time_range="7d",
            lat=46.4,
            lon=-163.8957,
            zoom=2.5,
        )
        assert url == (
            "https://worldmonitor.app/?lat=46.4000&lon=-163.8957&zoom=2.50&view=mena&timeRange=7d"
            "&layers=conflicts,hotspots,sanctions,weather,outages,natural"
        )

    def test_view_presets_supply_the_centre_and_zoom(self):
        url = WorldMonitorIntegration().build_monitor_url(view="europe", layers=["conflicts"])
        assert (
            url
            == "https://worldmonitor.app/?lat=50.0000&lon=10.0000&zoom=4.00&view=europe&timeRange=7d&layers=conflicts"
        )

    def test_an_unknown_view_uses_the_global_centre_but_keeps_its_name(self):
        url = WorldMonitorIntegration().build_monitor_url(view="atlantis", layers=[])
        assert "lat=20.0000&lon=0.0000&zoom=2.00&view=atlantis" in url
        assert url.endswith("&layers=")

    def test_zero_is_a_real_custom_coordinate_not_a_missing_one(self):
        url = WorldMonitorIntegration().build_monitor_url(view="europe", lat=0.0, lon=0.0, zoom=0.0, layers=["x"])
        assert "lat=0.0000&lon=0.0000&zoom=0.00" in url

    def test_gold_relevant_views_cover_four_regions_with_overrides(self):
        views = WorldMonitorIntegration().get_gold_relevant_views()
        assert list(views) == ["middle_east", "eastern_europe", "asia_pacific", "global_overview"]
        assert "lat=50.0000&lon=30.0000&zoom=4.50&view=europe" in views["eastern_europe"]
        assert views["middle_east"].endswith("layers=conflicts,hotspots,sanctions,military")
        assert views["global_overview"].endswith("layers=conflicts,hotspots,sanctions,weather,outages")

    def test_enhanced_views_bundle_everything_a_page_needs(self):
        wm = WorldMonitorIntegration()
        bundle = wm.get_enhanced_views()
        assert set(bundle) == {
            "gold_relevant_views",
            "crisis_views",
            "all_region_views",
            "full_global_url",
            "available_layers",
            "base_url",
            "crisis_labels",
            "region_labels",
        }
        assert set(bundle["crisis_views"]) == set(bundle["crisis_labels"])
        assert set(bundle["all_region_views"]) == set(bundle["region_labels"])
        assert len(bundle["crisis_views"]) == 6 and len(bundle["all_region_views"]) == 7
        assert bundle["available_layers"] == wm.DATA_LAYERS and len(wm.DATA_LAYERS) == 12
        assert bundle["full_global_url"].endswith("layers=" + ",".join(wm.DATA_LAYERS))
        assert "lat=49.0000&lon=32.0000&zoom=5.00" in bundle["crisis_views"]["ukraine_russia"]
        assert bundle["base_url"] == "https://worldmonitor.app"


# ── World Monitor API client ──────────────────────────────────────────────────


class TestApiClientConfiguration:
    def test_defaults(self):
        client = WorldMonitorAPIClient()
        assert client.base_url == "https://worldmonitor.app"
        assert client.timeout == 30
        assert client.cache_ttl == 300
        assert client.enabled_layers == ["conflicts", "country_intel", "news", "outages"]
        assert client.layer_weights == WorldMonitorAPIClient.GOLD_LAYER_WEIGHTS

    def test_self_hosted_url_beats_base_url_and_custom_weights_are_merged(self):
        client = WorldMonitorAPIClient(
            {"base_url": "http://a", "self_hosted_url": "http://b", "custom_weights": {"conflicts": 0.1, "new": 0.2}}
        )
        assert client.base_url == "http://b"
        assert client.layer_weights["conflicts"] == 0.1
        assert client.layer_weights["new"] == 0.2
        assert client.layer_weights["nuclear"] == 0.7  # untouched default
        assert WorldMonitorAPIClient.GOLD_LAYER_WEIGHTS["conflicts"] == 1.0  # class table not mutated

    def test_the_self_host_helper_configuration_is_accepted_by_the_client(self):
        client = WorldMonitorAPIClient(WorldMonitorSelfHostConfig.generate_hopefx_config("http://wm.local:5173"))
        assert client.base_url == "http://wm.local:5173"
        assert client.enabled_layers == ["conflicts", "country_intel", "theater", "news", "outages"]
        assert client.layer_weights["theater"] == 0.9


class TestApiClientRequests:
    async def test_success_returns_the_json_and_builds_the_url(self, http):
        client = WorldMonitorAPIClient({"base_url": "http://wm", "timeout": 6})
        http.route("/api/conflict/v1/list-acled-events", {"events": [1]})
        data = await client._make_request("/api/conflict/v1/list-acled-events", {"region": "x"})
        assert data == {"events": [1]}
        assert http.requests == [{"url": "http://wm/api/conflict/v1/list-acled-events", "params": {"region": "x"}}]
        assert http.session_kwargs[0]["timeout"].total == 6
        assert http.session_kwargs[0]["headers"]["Accept"] == "application/json"

    @pytest.mark.parametrize(
        "route",
        [
            {"status": 500},
            {"raises": aiohttp.ClientError("reset")},
            {"json_error": json.JSONDecodeError("bad", "doc", 0)},
            {"json_error": ValueError("not json")},
        ],
    )
    async def test_failures_return_none_instead_of_raising(self, http, route):
        client = WorldMonitorAPIClient({"base_url": "http://wm"})
        http.route("/api/x", {"never": "used"}, **route)
        assert await client._make_request("/api/x") is None

    async def test_second_identical_request_is_served_from_cache(self, http):
        client = WorldMonitorAPIClient({"base_url": "http://wm"})
        http.route("list-internet-outages", {"outages": [{"a": 1}]})
        first = await client._get_cached_or_fetch("outages")
        second = await client._get_cached_or_fetch("outages")
        assert first == second == {"outages": [{"a": 1}]}
        assert len(http.requests) == 1

    async def test_params_are_part_of_the_cache_key(self, http):
        client = WorldMonitorAPIClient({"base_url": "http://wm"})
        http.route("list-acled-events", {"events": []})
        await client._get_cached_or_fetch("conflicts", {"region": "a"})
        await client._get_cached_or_fetch("conflicts", {"region": "b"})
        await client._get_cached_or_fetch("conflicts", {"region": "a"})
        assert len(http.requests) == 2

    async def test_an_expired_entry_is_fetched_again(self, http):
        client = WorldMonitorAPIClient({"base_url": "http://wm", "cache_ttl": 60})
        http.route("list-internet-outages", {"outages": []})
        await client._get_cached_or_fetch("outages")
        key = next(iter(client._cache_timestamps))
        client._cache_timestamps[key] = datetime.now(UTC) - timedelta(seconds=61)
        await client._get_cached_or_fetch("outages")
        assert len(http.requests) == 2

    async def test_empty_or_failed_answers_are_not_cached(self, http):
        client = WorldMonitorAPIClient({"base_url": "http://wm"})
        http.route("list-internet-outages", {})
        assert await client._get_cached_or_fetch("outages") == {}
        assert client._cache == {}
        await client._get_cached_or_fetch("outages")
        assert len(http.requests) == 2

    async def test_a_layer_with_no_endpoint_makes_no_request(self, http, caplog):
        client = WorldMonitorAPIClient({"base_url": "http://wm"})
        with caplog.at_level(logging.WARNING, logger=LOGGER):
            assert await client._get_cached_or_fetch("theater") is None
        assert http.requests == []
        assert any("Unknown layer: theater" in r.getMessage() for r in caplog.records)

    async def test_clear_cache_forgets_everything(self, http):
        client = WorldMonitorAPIClient({"base_url": "http://wm"})
        http.route("list-internet-outages", {"outages": [1]})
        await client._get_cached_or_fetch("outages")
        client.clear_cache()
        assert client._cache == {} and client._cache_timestamps == {}
        await client._get_cached_or_fetch("outages")
        assert len(http.requests) == 2


class TestApiClientTypedGetters:
    @pytest.fixture
    def client(self):
        return WorldMonitorAPIClient({"base_url": "http://wm"})

    async def test_conflicts_prefer_events_then_data_and_pass_the_region(self, client, http):
        http.route("list-acled-events", {"events": [{"id": 1}], "data": [{"id": 2}]})
        assert await client.get_conflicts("Middle East") == [{"id": 1}]
        assert http.requests[0]["params"] == {"region": "Middle East"}
        client.clear_cache()
        http.requests.clear()
        http._routes.clear()
        http.route("list-acled-events", {"data": [{"id": 2}]})
        assert await client.get_conflicts() == [{"id": 2}]
        assert http.requests[0]["params"] == {}

    async def test_conflicts_are_empty_on_failure(self, client, http):
        http.route("list-acled-events", status=500)
        assert await client.get_conflicts() == []

    async def test_outages(self, client, http):
        http.route("list-internet-outages", {"outages": [{"x": 1}]})
        assert await client.get_outages() == [{"x": 1}]

    async def test_getters_for_layers_without_an_endpoint_answer_empty_and_ask_nobody(self, client, http):
        """Observed: ``country_intel``, ``theater``, ``news``, ``fires`` and ``flights`` are looked up in
        ``API_ENDPOINTS``, which has none of them, so these five getters can never return data
        (see the report: ``_get_cached_or_fetch`` logs "Unknown layer" and returns None)."""
        assert await client.get_country_intel("Iran") == {}
        assert await client.get_military_theater("mena") == {}
        assert await client.get_news_intel("gold", hours=6) == []
        assert await client.get_satellite_fires("Africa") == []
        assert await client.get_military_flights("Europe") == []
        assert http.requests == []

    async def test_news_params_are_built_before_the_layer_is_rejected(self, client, monkeypatch):
        seen: list[tuple[str, dict | None]] = []

        async def spy(layer, params=None):
            seen.append((layer, params))
            return {"articles": [{"t": 1}], "news": [{"t": 2}]}

        monkeypatch.setattr(client, "_get_cached_or_fetch", spy)
        assert await client.get_news_intel("gold", hours=6) == [{"t": 1}]
        assert seen == [("news", {"hours": 6, "topic": "gold"})]
        assert await client.get_country_intel("Iran") == {"articles": [{"t": 1}], "news": [{"t": 2}]}
        assert await client.get_satellite_fires("Africa") == []  # payload has no "fires" key
        assert await client.get_military_flights("Asia") == []


class TestApiClientRiskScore:
    @pytest.fixture
    def client(self):
        return WorldMonitorAPIClient(
            {"base_url": "http://wm", "enabled_layers": ["conflicts", "outages", "country_intel"]}
        )

    async def test_all_layers_skips_unknown_layers_failures_and_empty_answers(self, client, http):
        http.route("list-acled-events", {"events": [1, 2]})
        http.route("list-internet-outages", {})
        assert await client.get_all_layers() == {"conflicts": {"events": [1, 2]}}

    async def test_all_layers_tolerates_a_layer_that_raises(self, client, monkeypatch):
        async def fetch(layer, params=None):
            if layer == "conflicts":
                raise RuntimeError("boom")
            return {"outages": [1]}

        monkeypatch.setattr(client, "_get_cached_or_fetch", fetch)
        assert await client.get_all_layers() == {"outages": {"outages": [1]}}

    async def test_weighted_score_and_layer_breakdown(self, client, http):
        http.route("list-acled-events", {"events": [1, 2, 3]})  # score 30, weight 1.0
        http.route("list-internet-outages", {"events": [1, 2]})  # score 20, weight 0.5
        result = await client.calculate_gold_risk_score()
        assert result["layer_scores"] == {
            "conflicts": {"score": 30, "weight": 1.0, "event_count": 3},
            "outages": {"score": 20, "weight": 0.5, "event_count": 2},
        }
        assert result["global_risk_score"] == 26.7  # (30*1.0 + 20*0.5) / 1.5
        assert result["gold_outlook"] == "bearish"
        assert datetime.fromisoformat(result["timestamp"]).tzinfo is not None

    @pytest.mark.parametrize(
        ("events", "outlook"),
        [(10, "strongly_bullish"), (7, "strongly_bullish"), (5, "bullish"), (3, "neutral"), (2, "bearish")],
    )
    async def test_outlook_thresholds(self, http, events, outlook):
        client = WorldMonitorAPIClient({"base_url": "http://wm", "enabled_layers": ["conflicts"]})
        http.route("list-acled-events", {"events": list(range(events))})
        result = await client.calculate_gold_risk_score()
        assert result["global_risk_score"] == min(100, events * 10)
        assert result["gold_outlook"] == outlook

    async def test_list_payloads_count_by_length_and_other_shapes_count_zero(self, client, monkeypatch):
        async def all_layers():
            return {"conflicts": [1, 2, 3, 4], "outages": "unexpected", "country_intel": {"data": [1]}}

        monkeypatch.setattr(client, "get_all_layers", all_layers)
        result = await client.calculate_gold_risk_score()
        scores = {k: v["event_count"] for k, v in result["layer_scores"].items()}
        assert scores == {"conflicts": 4, "outages": 0, "country_intel": 1}
        assert result["layer_scores"]["country_intel"]["weight"] == 0.9

    async def test_no_data_at_all_has_no_score(self, client, http):
        # Was ``global_risk_score == 0``: a 0 from no data is a fabricated measurement (it was read as a calm,
        # gold-bearish world).  Nothing measured now means no score, said explicitly.
        result = await client.calculate_gold_risk_score()
        assert result["global_risk_score"] is None
        assert result["layer_scores"] == {}
        assert result["data_available"] is False
        assert result["unavailable_reason"] == "no World Monitor layer returned data"

    async def test_a_measured_result_says_it_was_measured(self, client, http):
        http.route("list-acled-events", {"events": [1]})
        result = await client.calculate_gold_risk_score()
        assert result["data_available"] is True and result["unavailable_reason"] is None

    async def test_no_data_is_not_a_bearish_signal(self, client, http):
        """Regression (2026-12-07): every source down reported gold_outlook 'bearish' (score 0 < _RISK_LOW)."""
        result = await client.calculate_gold_risk_score()
        assert result["gold_outlook"] != "bearish"
        assert result["gold_outlook"] == "unknown"


# ── Self-host helper ──────────────────────────────────────────────────────────


class TestSelfHostConfig:
    def test_setup_script_is_a_runnable_bash_script_for_the_right_repo(self):
        script = WorldMonitorSelfHostConfig.generate_setup_script()
        assert script.startswith("#!/bin/bash\n")
        assert "set -e" in script
        assert "git clone https://github.com/koala73/worldmonitor.git" in script
        assert "npm install" in script
        assert "http://localhost:5173" in script
        assert geo.create_self_hosted_setup() == script

    def test_generated_config_defaults_and_override(self):
        default = WorldMonitorSelfHostConfig.generate_hopefx_config()
        assert default["self_hosted_url"] == "http://localhost:5173"
        assert default["timeout"] == 30 and default["cache_ttl"] == 300
        assert default["custom_weights"]["conflicts"] == 1.0
        other = WorldMonitorSelfHostConfig.generate_hopefx_config("https://wm.example.org")
        assert other["self_hosted_url"] == "https://wm.example.org"

    def test_environment_template_names_only_optional_service_keys(self):
        assert set(WorldMonitorSelfHostConfig.ENV_TEMPLATE) == {
            "GROQ_API_KEY",
            "UPSTASH_REDIS_REST_URL",
            "UPSTASH_REDIS_REST_TOKEN",
            "OPENSKY_USERNAME",
            "OPENSKY_PASSWORD",
            "VESSELFINDER_API_KEY",
            "NASA_FIRMS_API_KEY",
        }
        assert "worldmonitor:" in WorldMonitorSelfHostConfig.DOCKER_COMPOSE_TEMPLATE


# ── Layer configuration ───────────────────────────────────────────────────────


@pytest.fixture
def isolated_layers(monkeypatch):
    """Give each test its own copy of the class-level table (a guard kept from when instances leaked into it)."""
    monkeypatch.setattr(CustomDataLayerConfig, "LAYER_CONFIGS", copy.deepcopy(CustomDataLayerConfig.LAYER_CONFIGS))


@pytest.mark.usefixtures("isolated_layers")
class TestCustomDataLayerConfig:
    def test_defaults_enable_eight_layers_and_leave_weather_and_protests_off(self):
        cfg = CustomDataLayerConfig()
        assert cfg.get_enabled_layers() == [
            "conflicts",
            "sanctions",
            "military",
            "hotspots",
            "natural",
            "outages",
            "nuclear",
            "pipelines",
        ]
        assert cfg.get_layer_weights()["conflicts"] == 1.0
        assert "weather" not in cfg.get_layer_weights()

    def test_constructor_overrides_merge_known_layers_and_add_new_ones(self):
        cfg = CustomDataLayerConfig({"weather": {"enabled": True}, "cables": {"enabled": True, "weight": 0.2}})
        assert cfg.layers["weather"]["enabled"] is True
        assert cfg.layers["weather"]["weight"] == 0.3  # untouched field kept
        assert cfg.layers["cables"] == {"enabled": True, "weight": 0.2}

    def test_enable_disable_and_weights(self):
        cfg = CustomDataLayerConfig()
        cfg.enable_layer("weather", 0.9)
        assert cfg.layers["weather"]["enabled"] is True and cfg.layers["weather"]["weight"] == 0.9
        cfg.enable_layer("protests")  # no weight given: keeps its own
        assert cfg.layers["protests"]["weight"] == 0.4
        cfg.enable_layer("brand_new")
        assert cfg.layers["brand_new"] == {"enabled": True, "weight": 0.5}
        cfg.disable_layer("conflicts")
        assert "conflicts" not in cfg.get_enabled_layers()
        cfg.disable_layer("never-heard-of-it")  # silently ignored
        assert "never-heard-of-it" not in cfg.layers

    def test_set_weight_is_clamped_and_ignores_unknown_layers(self):
        cfg = CustomDataLayerConfig()
        cfg.set_weight("conflicts", 5)
        cfg.set_weight("sanctions", -1)
        cfg.set_weight("nope", 0.5)
        assert cfg.layers["conflicts"]["weight"] == 1.0
        assert cfg.layers["sanctions"]["weight"] == 0.0
        assert "nope" not in cfg.layers

    def test_alert_thresholds(self):
        cfg = CustomDataLayerConfig()
        cfg.set_alert_threshold("nuclear", 9)
        cfg.set_alert_threshold("nope", 9)
        assert cfg.layers["nuclear"]["alert_threshold"] == 9
        assert "nope" not in cfg.layers

    def test_gold_optimised_config_groups_layers_by_correlation(self):
        gold = CustomDataLayerConfig().get_gold_optimized_config()
        assert gold["conflicts"]["enabled"] is True and gold["conflicts"]["weight"] == 1.0  # strong_positive
        assert gold["sanctions"]["enabled"] is True and gold["sanctions"]["weight"] == 0.9  # positive
        assert gold["natural"]["enabled"] is True
        assert gold["natural"]["weight"] == pytest.approx(0.35)  # moderate_positive is damped by 0.7
        assert gold["protests"]["enabled"] is True  # moderate_positive switches ON a layer that was off
        assert gold["weather"]["enabled"] is False  # weak_positive stays off
        unknown = CustomDataLayerConfig({"x": {"enabled": True, "weight": 1.0}}).get_gold_optimized_config()
        assert unknown["x"]["enabled"] is False  # no correlation recorded

    def test_provider_config_lists_enabled_layers_and_their_weights(self):
        cfg = CustomDataLayerConfig()
        cfg.disable_layer("pipelines")
        provider_cfg = cfg.to_provider_config()
        assert provider_cfg["data_layers"] == cfg.get_enabled_layers()
        assert provider_cfg["custom_weights"] == cfg.get_layer_weights()
        assert "pipelines" not in provider_cfg["data_layers"]

    def test_factory_without_optimisation_returns_the_plain_table(self):
        cfg = geo.get_custom_layer_config(gold_optimized=False, custom_layers={"weather": {"enabled": True}})
        assert "weather" in cfg.get_enabled_layers()
        assert cfg.layers["natural"]["weight"] == 0.5

    def test_factory_with_optimisation_applies_the_gold_table(self):
        cfg = geo.get_custom_layer_config()
        assert cfg.layers["natural"]["weight"] == pytest.approx(0.35)
        assert cfg.layers["weather"]["enabled"] is False


class TestCustomDataLayerConfigSharedStateDefects:
    """Regressions for two defects fixed on 2026-12-07; both reproduced from a clean interpreter with no
    fixture isolation (the fixture only keeps any damage inside one test)."""

    @pytest.fixture(autouse=True)
    def _restore(self, isolated_layers):
        return None

    def test_one_instance_does_not_change_another(self):
        """Regression (2026-12-07): __init__ shallow-copied LAYER_CONFIGS, so instances shared layer dicts."""
        a = CustomDataLayerConfig()
        a.disable_layer("conflicts")
        assert "conflicts" in CustomDataLayerConfig().get_enabled_layers()
        assert CustomDataLayerConfig.LAYER_CONFIGS["conflicts"]["enabled"] is True
        added = {"enabled": True, "weight": 0.2}
        CustomDataLayerConfig({"cables": added}).set_weight("cables", 0.9)
        assert added["weight"] == 0.2  # a caller's override dict is copied, not aliased

    def test_the_gold_optimised_factory_is_repeatable(self):
        """Regression (2026-12-07): each call damped 'natural' again: 0.5 -> 0.35 -> 0.245."""
        first = geo.get_custom_layer_config().layers["natural"]["weight"]
        second = geo.get_custom_layer_config().layers["natural"]["weight"]
        assert second == pytest.approx(first)
        assert first == pytest.approx(0.35)  # damped exactly once
        assert CustomDataLayerConfig.LAYER_CONFIGS["natural"]["weight"] == 0.5


# ── Module-level singletons and convenience functions ─────────────────────────


class TestModuleHelpers:
    @pytest.fixture(autouse=True)
    def _fresh_singletons(self, monkeypatch):
        monkeypatch.setattr(geo, "_geopolitical_provider", None)
        monkeypatch.setattr(geo, "_api_client", None)

    def test_provider_is_created_once_with_the_first_configuration(self):
        first = geo.get_geopolitical_provider({"cache_ttl": 11})
        second = geo.get_geopolitical_provider({"cache_ttl": 99})
        assert first is second
        assert first.cache_ttl == 11

    def test_api_client_is_created_once_with_the_first_configuration(self):
        first = geo.get_api_client({"timeout": 4})
        second = geo.get_api_client({"timeout": 8})
        assert first is second
        assert first.timeout == 4

    async def test_gold_signal_from_the_provider(self, monkeypatch):
        provider = geo.get_geopolitical_provider()
        event = _ev(gold_impact=GoldImpact.BULLISH, risk_score=55.0, region="Gulf")

        async def current(force_refresh=False):
            return [event]

        monkeypatch.setattr(provider, "get_current_events", current)
        signal = await geo.get_gold_geopolitical_signal()
        assert signal["symbol"] == "XAUUSD"
        assert signal["direction"] == "BUY"
        assert signal["key_regions"] == ["Gulf"]

    async def test_gold_signal_from_the_api_uses_the_shared_client(self, http):
        http.route("list-acled-events", {"events": list(range(6))})
        result = await geo.get_gold_signal_from_api({"base_url": "http://wm", "enabled_layers": ["conflicts"]})
        assert result["global_risk_score"] == 60
        assert result["gold_outlook"] == "bullish"
        assert geo.get_api_client() is geo.get_api_client()
        assert http.urls() == ["http://wm/api/conflict/v1/list-acled-events"]


# ── A consumer of the assessment ──────────────────────────────────────────────


class TestSentimentConsumerSkipsAnUnmeasuredRisk:
    """``api.news.get_sentiment_for_symbol`` turns the assessment into a gold score; an unmeasured
    assessment (no score) must contribute nothing, not a number."""

    @staticmethod
    def _assessment(score, available):
        return GeopoliticalRiskAssessment(
            global_risk_score=score,
            gold_outlook=GoldImpact.NEUTRAL if available else GoldImpact.UNKNOWN,
            active_conflicts=0,
            sanctions_count=0,
            hotspots=0,
            high_risk_regions=[],
            key_events=[],
            country_risks={},
            trading_recommendations=[],
            data_available=available,
        )

    @pytest.mark.parametrize(
        ("score", "available", "geo_score"), [(None, False, 0.0), (50.0, False, 0.0), (50.0, True, 0.5)]
    )
    async def test_gold_score_only_from_a_measured_risk(self, provider, monkeypatch, score, available, geo_score):
        import types

        import news.sentiment as sentiment_mod
        from api import news as api_news

        class _Analyzer:  # the lexical sentiment path is not under test here
            def analyze_batch(self, texts):
                return types.SimpleNamespace(polarity=0.0, confidence=0.5, label="neutral")

        monkeypatch.setattr(sentiment_mod, "FinancialSentimentAnalyzer", _Analyzer)

        async def assess():
            return self._assessment(score, available)

        monkeypatch.setattr(provider, "get_risk_assessment", assess)
        monkeypatch.setattr(geo, "_geopolitical_provider", provider)
        result = await api_news.get_sentiment_for_symbol("XAUUSD")
        assert result["geopolitical_score"] == geo_score
        assert result["gold_score"] == round(geo_score * 0.8, 4)
