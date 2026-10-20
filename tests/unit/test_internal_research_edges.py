"""Edge behaviour of the internal research search, beyond the happy paths.

`test_hub_internal_research.py` covers provenance, staleness, and the refusal of
unavailable sources. This file covers what it does not: how timestamps are read or
rejected, how each shape of loader output is normalised, what happens when a loader
has an unusual signature or raises, which document sections are admitted, and that
a record with no title or body is dropped rather than shown as an empty citation.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from ai.assistant import internal_research as ir
from ai.assistant import knowledge

pytestmark = pytest.mark.unit

NOW = datetime(2026, 10, 20, 12, 0, tzinfo=UTC)


class TestTimestamps:
    def test_a_z_suffix_is_read_as_utc(self):
        assert ir._iso("2026-10-20T11:00:00Z") == "2026-10-20T11:00:00+00:00"

    def test_a_naive_datetime_is_taken_as_utc(self):
        assert ir._iso(datetime(2026, 10, 20, 9, 0)) == "2026-10-20T09:00:00+00:00"

    def test_an_unreadable_timestamp_is_absent_not_guessed(self):
        assert ir._iso("last tuesday, probably") is None
        assert ir._iso("") is None
        assert ir._iso(None) is None

    def test_an_unparseable_as_of_is_unknown_freshness(self):
        assert ir._freshness("not-a-date", NOW) == "unknown"

    def test_a_timestamp_in_the_future_is_unknown_freshness(self):
        future = (NOW + timedelta(hours=2)).isoformat()
        assert ir._freshness(future, NOW) == "unknown"

    def test_freshness_splits_at_the_seven_day_line(self):
        recent = (NOW - timedelta(days=6)).isoformat()
        old = (NOW - timedelta(days=8)).isoformat()
        assert ir._freshness(recent, NOW) == "fresh"
        assert ir._freshness(old, NOW) == "stale"
        assert ir._freshness(None, NOW) == "unknown"


class TestSlugsAndNormalisation:
    def test_a_heading_becomes_a_stable_anchor(self):
        assert ir._slugify("Risk Limits, Daily!") == "risk-limits-daily"

    def test_a_plain_string_record_is_its_own_title(self):
        item = ir._normalise_item("CPI rises", source_kind="news", source_default="news", now=NOW)
        assert item is not None
        assert item["title"] == "CPI rises"
        assert item["citation_state"] == "partial"

    def test_bytes_are_read_the_same_as_text(self):
        item = ir._normalise_item(b"Payrolls", source_kind="news", source_default="news", now=NOW)
        assert item is not None and item["title"] == "Payrolls"

    def test_an_object_record_is_read_by_attribute(self):
        record = SimpleNamespace(headline="Oil steadies", description="Brent up 0.4%", url="https://example.invalid/a")
        item = ir._normalise_item(record, source_kind="news", source_default="news", now=NOW)
        assert item is not None
        assert item["title"] == "Oil steadies"
        assert item["summary"] == "Brent up 0.4%"
        assert item["citation_state"] == "complete"

    def test_a_record_with_neither_title_nor_body_is_dropped(self):
        assert ir._normalise_item({"source": "news"}, source_kind="news", source_default="news", now=NOW) is None
        assert ir._normalise_item(SimpleNamespace(), source_kind="news", source_default="news", now=NOW) is None

    def test_a_body_without_a_title_still_yields_an_item(self):
        item = ir._normalise_item({"body": "Only a body"}, source_kind="news", source_default="news", now=NOW)
        assert item is not None and item["title"] == "Only a body"


class TestLoaderCalling:
    def test_a_loader_that_takes_only_a_limit_is_called_with_it(self, monkeypatch):
        monkeypatch.setattr(knowledge, "_doc_sections", lambda: ())
        seen = {}

        def loader(limit):
            seen["limit"] = limit
            return [{"title": "Fed holds"}]

        result = ir.search_internal_research("rates", now=NOW, news_loader=loader)
        assert seen["limit"] == ir.MAX_ITEMS
        assert result["items"][0]["title"] == "Fed holds"

    def test_a_loader_that_takes_no_arguments_is_still_called(self, monkeypatch):
        monkeypatch.setattr(knowledge, "_doc_sections", lambda: ())
        result = ir.search_internal_research("rates", now=NOW, news_loader=lambda: [{"title": "Quiet day"}])
        assert result["items"][0]["title"] == "Quiet day"

    def test_a_loader_returning_text_yields_no_items_and_no_crash(self, monkeypatch):
        monkeypatch.setattr(knowledge, "_doc_sections", lambda: ())
        result = ir.search_internal_research("rates", now=NOW, news_loader=lambda **_: "a string, not records")
        assert result["available"] is True and result["status"] == "empty"

    def test_a_loader_returning_none_yields_no_items(self, monkeypatch):
        monkeypatch.setattr(knowledge, "_doc_sections", lambda: ())
        result = ir.search_internal_research("rates", now=NOW, news_loader=lambda **_: None)
        assert result["status"] == "empty"

    def test_records_nested_under_a_known_key_are_found(self, monkeypatch):
        monkeypatch.setattr(knowledge, "_doc_sections", lambda: ())
        result = ir.search_internal_research(
            "rates", now=NOW, research_loader=lambda **_: {"headlines": [{"title": "Nested headline"}]}
        )
        assert result["items"][0]["title"] == "Nested headline"

    def test_a_loader_that_raises_is_a_named_partial_failure(self, monkeypatch):
        monkeypatch.setattr(knowledge, "_doc_sections", lambda: ())

        def broken(**_):
            raise RuntimeError("upstream fell over")

        result = ir.search_internal_research("rates", now=NOW, news_loader=broken)
        assert result["available"] is False
        assert result["reason"] == "news: RuntimeError"

    def test_one_failing_loader_does_not_hide_a_working_one(self, monkeypatch):
        monkeypatch.setattr(knowledge, "_doc_sections", lambda: ())

        def broken(**_):
            raise RuntimeError("down")

        result = ir.search_internal_research(
            "rates",
            now=NOW,
            news_loader=broken,
            calendar_loader=lambda **_: [{"title": "CPI release", "scheduled_time": NOW.isoformat()}],
        )
        assert result["available"] is True
        assert result["status"] == "partial"  # a failure is still said out loud
        assert result["items"][0]["source"] == "economic_calendar"

    def test_a_loader_reporting_itself_unavailable_is_recorded_with_its_reason(self, monkeypatch):
        monkeypatch.setattr(knowledge, "_doc_sections", lambda: ())
        result = ir.search_internal_research(
            "rates", now=NOW, news_loader=lambda **_: {"available": False, "reason": "quota spent"}
        )
        assert result["available"] is False
        assert result["reason"] == "news: quota spent"

    def test_an_empty_query_is_refused_with_its_reason(self):
        result = ir.search_internal_research("   ", now=NOW)
        assert result["available"] is False
        assert result["reason"] == "query_required"


class TestDocumentSections:
    def test_only_admitted_documents_are_searched(self, monkeypatch):
        admitted = knowledge.DOC_SOURCES[0]
        monkeypatch.setattr(
            knowledge,
            "_doc_sections",
            lambda: (
                knowledge.Section(source="secrets/keys.md", heading="Keys", body="rates keys"),
                knowledge.Section(source=admitted, heading="Rates", body="how rates move"),
            ),
        )
        monkeypatch.setattr(knowledge, "rank", lambda q, sections, limit: list(sections))
        items = ir._doc_items("rates", NOW)
        assert [item["source"] for item in items] == [admitted]
        assert items[0]["locator"] == f"{admitted}#rates"
        assert items[0]["source_kind"] == "documentation"

    def test_an_unreadable_document_has_no_invented_age(self, monkeypatch):
        source = knowledge.DOC_SOURCES[0]
        monkeypatch.setattr(
            knowledge, "_doc_sections", lambda: (knowledge.Section(source=source, heading="H", body="rates"),)
        )
        monkeypatch.setattr(knowledge, "rank", lambda q, sections, limit: list(sections))
        monkeypatch.setattr(knowledge, "_ROOT", ir.Path("/nonexistent-root-for-test"))
        (item,) = ir._doc_items("rates", NOW)
        assert item["as_of"] is None
        assert item["freshness"] == "unknown"
