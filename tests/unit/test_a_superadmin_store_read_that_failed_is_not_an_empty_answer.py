# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
A superadmin read that could not reach the store must not answer "none" (F-50, the reader half).

`tests/unit/test_a_superadmin_control_without_a_store_does_not_claim_success.py` covers the 21 controls
that reported `{"ok": true}` on the path where nothing had been written. This file covers the other
direction of the same defect, which the census measured separately: six loaders and five savers inside
`api/superadmin/` acquired the client **themselves**, so no caller ever saw whether the read had happened.
They all answered `[]` for two different facts:

    "the store answered, and holds no reports"        → `total: 0` is a measurement
    "the store never answered"                        → `total: 0` is a fabrication

and one of them turned that fabrication into an HTTP verdict: `delete_report` read `[]`, concluded the
report did not exist, and issued **404 Report not found** out of a store that had never answered. The
whitelabel GETs did the same with **404 Tenant not found**; the report download served **404 Report not
found**; the remediation log answered `total: 0` — "no remediation has ever been taken".

The six readers now go through `api/superadmin/_store.py`, which returns the rows **and** a reason, and
the routes carry it in the vocabulary WP-12 already established (`availability` / `measurement_status` /
`unavailable_reason`, plus `total_unfiltered: None` when nobody took the count).

Three shapes, decided per route and asserted below:

* a read whose whole answer is a measurement raises **503 with a reason** (`store_unreadable`) — never a
  404, which asserts an absence nobody measured;
* a read that merges the store with a second source (the audit log, the in-process healer) keeps its rows
  and says which half is missing (`store_read_note`);
* a read-**modify**-write **refuses** when the read failed. This is the destructive half, and it has its
  own class below: the old code appended to the empty read and wrote the one-element list back over
  whatever the store really held. A corrupt key was therefore *erased* by the next update.

The substitute is refused on the read path and accepted on the write path, deliberately: in development
it is the store, but an absence read out of an in-process stand-in is not a measurement of the real one
(`tests/unit/test_an_incident_is_not_an_empty_store.py`, WP-12). `TestTheSubstituteIsNotAStoreToReadFrom`
pins that.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import fakeredis
import pytest
from fastapi import HTTPException

from api.superadmin import _store, compliance, diagnostics, gdpr, reporting, whitelabel
from cache.redis_client import _get_or_create_fakeredis

pytestmark = pytest.mark.unit

USER = SimpleNamespace(sub="test-superadmin")


class _ConnectedFakeredis(fakeredis.FakeRedis):
    """A client the platform judges **connected**.

    `is_redis_substitute()` decides structurally, by `type(client).__module__`, so a fakeredis subclass
    claiming the `redis` package is indistinguishable from a connected server — the same device as
    `ConnectedStore` in `tests/unit/test_an_incident_is_not_an_empty_store.py`. It is not a claim that a
    live client behaves like this; it is how these tests get a store that *answers*.
    """

    __module__ = "redis"


def _call(endpoint, kwargs: dict) -> dict:
    import asyncio
    import inspect

    result = endpoint(**kwargs)
    if inspect.isawaitable(result):
        result = asyncio.run(result)
    assert isinstance(result, dict), f"{endpoint} answered {result!r}, not a body"
    return result


def asyncio_run_download(report_id: str):
    """`download_report` is an async route returning a streaming response."""
    import asyncio

    return asyncio.run(reporting.download_report(report_id=report_id, user=USER))


def _raises(endpoint, kwargs: dict):
    import asyncio
    import inspect

    with pytest.raises(HTTPException) as caught:
        result = endpoint(**kwargs)
        if inspect.isawaitable(result):
            asyncio.run(result)
    return caught.value


@pytest.fixture
def no_store(monkeypatch: pytest.MonkeyPatch) -> None:
    """No client at all — what every non-development environment with a dead Redis gets."""
    from cache import redis_client

    monkeypatch.setattr(redis_client, "get_sync_redis_client", lambda *a, **k: None)


@pytest.fixture
def the_store(monkeypatch: pytest.MonkeyPatch):
    """A store that answers, and holds what the test puts in it."""
    from cache import redis_client

    client = _ConnectedFakeredis(decode_responses=True)
    monkeypatch.setattr(redis_client, "get_sync_redis_client", lambda *a, **k: client)
    return client


@pytest.fixture
def substitute(monkeypatch: pytest.MonkeyPatch):
    """The genuine in-process substitute — what a development run and CI are handed."""
    from cache import redis_client

    monkeypatch.setattr(redis_client, "get_sync_redis_client", lambda *a, **k: _get_or_create_fakeredis())
    assert redis_client.is_redis_substitute(_get_or_create_fakeredis()) is True


# ── the reason vocabulary, at the store function itself ──────────────────────


class TestTheStoreReaderReportsWhyItCouldNotRead:
    def test_no_client_with_a_configured_url_is_unreachable(self, monkeypatch, no_store):
        monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6399/0")

        assert _store.read_json_list("k", what="thing") == ([], "redis_unreachable")

    def test_no_client_and_no_url_is_not_configured(self, monkeypatch, no_store):
        monkeypatch.delenv("REDIS_URL", raising=False)

        assert _store.read_json_list("k", what="thing") == ([], "redis_not_configured")

    def test_the_substitute_is_refused_by_the_reader(self, substitute):
        assert _store.read_json_list("k", what="thing") == ([], "redis_substitute_not_connected")

    def test_an_absent_key_on_a_connected_store_is_a_real_measurement(self, the_store):
        # The other side of the finding: this one IS "none", and must not be refused.
        assert _store.read_json_list("k", what="thing") == ([], None)

    def test_corrupt_json_is_unreadable_not_empty(self, the_store):
        the_store.set("k", "{not json")

        assert _store.read_json_list("k", what="thing") == ([], "thing_store_unreadable")

    def test_json_that_is_not_a_list_is_reported_as_such(self, the_store):
        the_store.set("k", json.dumps({"a": 1}))

        assert _store.read_json_list("k", what="thing") == ([], "thing_store_not_a_list")

    def test_a_present_list_comes_back_with_no_reason(self, the_store):
        the_store.set("k", json.dumps([{"a": 1}]))

        assert _store.read_json_list("k", what="thing") == ([{"a": 1}], None)

    def test_the_text_reader_uses_the_same_vocabulary(self, the_store):
        assert _store.read_text_value("csv:x", what="report_csv") == (None, None)
        the_store.set("csv:x", "a,b\n1,2\n")
        assert _store.read_text_value("csv:x", what="report_csv") == ("a,b\n1,2\n", None)

    def test_a_reader_refusal_names_the_reason_and_the_claim_it_is_not_making(self):
        fields = _store.availability_fields("thing_store_unreadable", unfiltered=7)

        assert fields["availability"] == "unavailable"
        assert fields["measurement_status"] == "unmeasured"
        assert fields["unavailable_reason"] == "thing_store_unreadable"
        # A count nobody took is not a number.
        assert fields["total_unfiltered"] is None

    def test_a_measured_answer_reports_its_count(self):
        fields = _store.availability_fields(None, unfiltered=7)

        assert fields["availability"] == "measured"
        assert fields["total_unfiltered"] == 7
        assert fields["unavailable_reason"] is None

    def test_the_multi_source_note_is_scoped_to_the_store(self):
        assert _store.store_read_note("redis_unreachable") == {
            "store_availability": "unavailable",
            "store_unavailable_reason": "redis_unreachable",
        }
        assert _store.store_read_note(None) == {"store_availability": "measured", "store_unavailable_reason": None}

    def test_a_control_refusal_keeps_its_sentence_when_a_reason_is_added(self, no_store):
        # The fold-in: a caller passing `detail=` must not be able to drop the part that matters.
        refusal = _store.store_unavailable("update_aml_alert", detail="aml_alerts_store_unreadable")

        assert refusal["ok"] is False
        assert refusal["control"] == "update_aml_alert"
        assert "update_aml_alert was NOT applied" in refusal["detail"]
        assert "aml_alerts_store_unreadable" in refusal["detail"]
        assert "do not read this as an empty result" in refusal["detail"]


# ── the list routes carry the reason instead of inventing an empty answer ────

#: Routes that merge the store with the DB audit log: the answer stays, and says which half is missing.
MERGED_READERS = [
    (
        "get_aml_alerts",
        compliance.get_aml_alerts,
        {"status": None, "severity": None, "limit": 50, "user": USER},
    ),
    ("get_sanctions_hits", compliance.get_sanctions_hits, {"status": None, "limit": 50, "user": USER}),
    (
        "get_gdpr_requests",
        gdpr.get_gdpr_requests,
        {"status": None, "request_type": None, "limit": 50, "user": USER},
    ),
]

#: Routes whose only source is the store: the rows are not theirs to invent at all.
SINGLE_SOURCE_READERS = [
    ("get_regulatory_reports", compliance.get_regulatory_reports, {"user": USER}),
    ("list_reports", reporting.list_reports, {"user": USER}),
    ("list_tenants", whitelabel.list_tenants, {"status": None, "limit": 50, "user": USER}),
]


@pytest.mark.parametrize(("label", "endpoint", "kwargs"), MERGED_READERS, ids=[r[0] for r in MERGED_READERS])
def test_a_merged_reader_says_which_source_it_could_not_read(label, endpoint, kwargs, no_store):
    answer = _call(endpoint, kwargs)

    assert answer["store_availability"] == "unavailable", f"{label} claims the store answered: {answer}"
    assert answer["store_unavailable_reason"] in ("redis_unreachable", "redis_not_configured"), answer


@pytest.mark.parametrize(
    ("label", "endpoint", "kwargs"), SINGLE_SOURCE_READERS, ids=[r[0] for r in SINGLE_SOURCE_READERS]
)
def test_a_single_source_reader_does_not_present_an_unread_store_as_empty(label, endpoint, kwargs, no_store):
    answer = _call(endpoint, kwargs)

    assert answer["availability"] == "unavailable", f"{label} still reports a measured answer: {answer}"
    assert answer["measurement_status"] == "unmeasured", answer
    assert answer["unavailable_reason"] in ("redis_unreachable", "redis_not_configured"), answer
    assert answer["total_unfiltered"] is None, f"{label} invented a count: {answer}"


@pytest.mark.parametrize(
    ("label", "endpoint", "kwargs"), SINGLE_SOURCE_READERS, ids=[r[0] for r in SINGLE_SOURCE_READERS]
)
def test_the_same_reader_measures_again_when_the_store_answers(label, endpoint, kwargs, the_store):
    """A repair that refuses a working store is not a repair: `total_unfiltered: 0` is the truth here."""
    answer = _call(endpoint, kwargs)

    assert answer["availability"] == "measured", answer
    assert answer["unavailable_reason"] is None, answer
    assert answer["total_unfiltered"] == 0, answer


# ── reads whose whole answer is a measurement: 503, never a 404 ──────────────

MEASUREMENT_READERS = [
    ("get_tenant", whitelabel.get_tenant, {"tenant_id": "t-1", "user": USER}, "Tenant not found"),
    ("get_tenant_api_keys", whitelabel.get_tenant_api_keys, {"tenant_id": "t-1", "user": USER}, "Tenant not found"),
    ("get_tenant_usage", whitelabel.get_tenant_usage, {"tenant_id": "t-1", "user": USER}, "Tenant not found"),
    ("download_report", reporting.download_report, {"report_id": "r-1", "user": USER}, "Report not found"),
]


@pytest.mark.parametrize(
    ("label", "endpoint", "kwargs", "not_found_detail"), MEASUREMENT_READERS, ids=[r[0] for r in MEASUREMENT_READERS]
)
def test_a_reader_that_could_not_read_does_not_assert_the_record_is_absent(
    label, endpoint, kwargs, not_found_detail, no_store
):
    exc = _raises(endpoint, kwargs)

    assert exc.status_code == 503, f"{label} answered {exc.status_code} out of a store it never read"
    assert exc.detail["error"] == "redis_unavailable", exc.detail
    assert exc.detail["reason"] in ("redis_unreachable", "redis_not_configured"), exc.detail
    assert "not a claim" in exc.detail["note"], exc.detail
    assert not_found_detail not in json.dumps(exc.detail), exc.detail


@pytest.mark.parametrize(
    ("label", "endpoint", "kwargs", "not_found_detail"), MEASUREMENT_READERS, ids=[r[0] for r in MEASUREMENT_READERS]
)
def test_the_same_reader_still_says_not_found_when_the_store_answered(
    label, endpoint, kwargs, not_found_detail, the_store
):
    """The 404 is correct when it comes *out of* an answer — that is the whole distinction."""
    exc = _raises(endpoint, kwargs)

    assert exc.status_code == 404, f"{label}: {exc.detail}"
    assert exc.detail == not_found_detail


# ── read-modify-write: the failed read must not let the write truncate ──────

#: (label, endpoint, kwargs) — every control that reads a list and writes it back.
REFUSING_CONTROLS = [
    (
        "update_aml_alert",
        compliance.update_aml_alert,
        {"alert_id": "aml_1", "body": {"status": "reviewed"}, "user": USER},
    ),
    ("clear_sanctions_hit", compliance.clear_sanctions_hit, {"hit_id": "sanc_1", "user": USER}),
    ("trigger_regulatory_report", compliance.trigger_regulatory_report, {"body": {}, "user": USER}),
    ("process_gdpr_request", gdpr.process_gdpr_request, {"req_id": "gdpr_1", "body": {}, "user": USER}),
    ("create_tenant", whitelabel.create_tenant, {"body": {"name": "Acme"}, "user": USER}),
    ("update_tenant", whitelabel.update_tenant, {"tenant_id": "t-1", "body": {"name": "x"}, "user": USER}),
    ("suspend_tenant", whitelabel.suspend_tenant, {"tenant_id": "t-1", "user": USER}),
    ("activate_tenant", whitelabel.activate_tenant, {"tenant_id": "t-1", "user": USER}),
    ("delete_tenant", whitelabel.delete_tenant, {"tenant_id": "t-1", "user": USER}),
    ("rotate_tenant_api_key", whitelabel.rotate_tenant_api_key, {"tenant_id": "t-1", "user": USER}),
    ("delete_report", reporting.delete_report, {"report_id": "r-1", "user": USER}),
]


@pytest.mark.parametrize(("label", "endpoint", "kwargs"), REFUSING_CONTROLS, ids=[r[0] for r in REFUSING_CONTROLS])
def test_a_read_modify_write_refuses_when_the_read_failed(label, endpoint, kwargs, no_store):
    answer = _call(endpoint, kwargs)

    assert answer["ok"] is False, f"{label} reports success without a readable store: {answer}"
    assert answer["error"] == "redis_unavailable", answer
    assert answer["control"] == label, answer
    assert label in answer["detail"], answer
    assert "redis_unreachable" in answer["detail"] or "redis_not_configured" in answer["detail"], answer


class TestAFailedReadDoesNotLetTheWriteTruncateTheStore:
    """A corrupt key used to be *erased* by the next update: `[]` + the one new row, written back."""

    def test_a_corrupt_alert_list_is_not_overwritten_by_an_update(self, the_store):
        corrupt = "{corrupt"
        the_store.set(compliance._AML_ALERTS_KEY, corrupt)
        answer = _call(
            compliance.update_aml_alert,
            {"alert_id": "aml_1", "body": {"status": "reviewed"}, "user": USER},
        )

        assert answer["ok"] is False, answer
        assert "aml_alerts_store_unreadable" in answer["detail"], answer
        assert the_store.get(compliance._AML_ALERTS_KEY) == corrupt, "the store was rewritten from a failed read"

    def test_a_payload_that_is_not_a_list_is_not_overwritten_by_an_update(self, the_store):
        payload = json.dumps({"alert_id": "aml_9"})
        the_store.set(compliance._AML_ALERTS_KEY, payload)
        answer = _call(
            compliance.update_aml_alert,
            {"alert_id": "aml_1", "body": {"status": "reviewed"}, "user": USER},
        )

        assert "aml_alerts_store_not_a_list" in answer["detail"], answer
        assert the_store.get(compliance._AML_ALERTS_KEY) == payload

    def test_a_readable_store_still_gets_the_update(self, the_store):
        # The positive control: the guard is a guard, not a blanket refusal.
        the_store.set(compliance._AML_ALERTS_KEY, json.dumps([{"alert_id": "aml_1", "status": "open"}]))
        answer = _call(
            compliance.update_aml_alert,
            {"alert_id": "aml_1", "body": {"status": "reviewed"}, "user": USER},
        )

        assert answer["ok"] is True, answer
        stored = json.loads(the_store.get(compliance._AML_ALERTS_KEY))
        assert stored[0]["status"] == "reviewed"
        assert stored[0]["reviewed_by"] == USER.sub

    def test_a_corrupt_gdpr_list_is_not_overwritten_by_processing_a_request(self, the_store):
        corrupt = "{corrupt"
        the_store.set(gdpr._GDPR_REQUESTS_KEY, corrupt)
        answer = _call(
            gdpr.process_gdpr_request,
            {"req_id": "gdpr_1", "body": {"action": "approve"}, "user": USER},
        )

        assert answer["ok"] is False, answer
        assert "gdpr_requests_store_unreadable" in answer["detail"], answer
        assert the_store.get(gdpr._GDPR_REQUESTS_KEY) == corrupt

    def test_a_corrupt_tenant_store_is_not_overwritten_by_a_suspend(self, the_store):
        corrupt = "not json at all"
        the_store.set(whitelabel._TENANTS_KEY, corrupt)
        answer = _call(whitelabel.suspend_tenant, {"tenant_id": "t-1", "user": USER})

        assert answer["ok"] is False, answer
        assert "tenants_store_unreadable" in answer["detail"], answer
        assert the_store.get(whitelabel._TENANTS_KEY) == corrupt

    def test_a_readable_tenant_store_still_creates(self, the_store):
        the_store.set(whitelabel._TENANTS_KEY, json.dumps([{"tenant_id": "t-0", "name": "Existing"}]))
        answer = _call(whitelabel.create_tenant, {"body": {"name": "Acme"}, "user": USER})

        assert answer["ok"] is True, answer
        stored = json.loads(the_store.get(whitelabel._TENANTS_KEY))
        assert [t["name"] for t in stored] == ["Acme", "Existing"], stored

    def test_a_readable_report_store_still_files_a_report(self, the_store):
        answer = _call(reporting.generate_report, {"body": {"type": "user_summary"}, "user": USER})

        assert answer["ok"] is True, answer
        stored = json.loads(the_store.get(reporting._REPORTS_KEY))
        assert [r["report_id"] for r in stored] == [answer["report"]["report_id"]]

    def test_deleting_a_report_that_is_there_still_works_and_says_so(self, the_store):
        report = {"report_id": "r-1", "type": "user_summary", "period": "monthly"}
        the_store.set(reporting._REPORTS_KEY, json.dumps([report]))
        answer = _call(reporting.delete_report, {"report_id": "r-1", "user": USER})

        assert answer["ok"] is True, answer
        assert answer["csv_cache_deleted"] is False, "no cached CSV was there to remove, and the field says so"
        assert json.loads(the_store.get(reporting._REPORTS_KEY)) == []

    def test_deleting_a_report_removes_its_cached_csv_too(self, the_store):
        report = {"report_id": "r-2", "type": "user_summary", "period": "monthly"}
        the_store.set(reporting._REPORTS_KEY, json.dumps([report]))
        the_store.set("superadmin:report:data:r-2", "a,b\n1,2\n")
        answer = _call(reporting.delete_report, {"report_id": "r-2", "user": USER})

        assert answer["ok"] is True, answer
        assert answer["csv_cache_deleted"] is True, answer
        assert the_store.get("superadmin:report:data:r-2") is None


# ── the substitute is not a store to take a reading out of ───────────────────


class TestTheSubstituteIsNotAStoreToReadFrom:
    def test_listing_reports_out_of_the_substitute_does_not_claim_zero(self, substitute):
        answer = _call(reporting.list_reports, {"user": USER})

        assert answer["reports"] == [], answer
        assert answer["availability"] == "unavailable", answer
        assert answer["unavailable_reason"] == "redis_substitute_not_connected", answer
        assert answer["total_unfiltered"] is None, answer

    def test_listing_tenants_out_of_the_substitute_does_not_claim_none(self, substitute):
        answer = _call(whitelabel.list_tenants, {"status": None, "limit": 50, "user": USER})

        assert answer["availability"] == "unavailable", answer
        assert answer["unavailable_reason"] == "redis_substitute_not_connected", answer

    def test_a_tenant_read_out_of_the_substitute_is_503_not_404(self, substitute):
        exc = _raises(whitelabel.get_tenant, {"tenant_id": "t-1", "user": USER})

        assert exc.status_code == 503, exc.detail
        assert exc.detail["reason"] == "redis_substitute_not_connected", exc.detail

    def test_the_remediation_log_out_of_the_substitute_does_not_claim_none_was_taken(self, substitute, monkeypatch):
        monkeypatch.setattr(diagnostics, "_get_healer", lambda: None)
        answer = _call(diagnostics.get_remediation_log, {"limit": 50, "user": USER})

        assert answer["entries"] == [], answer
        assert answer["source"] == "store", answer
        assert answer["availability"] == "unavailable", answer
        assert answer["unavailable_reason"] == "redis_substitute_not_connected", answer
        assert answer["total_unfiltered"] is None, answer

    def test_the_healer_branch_is_a_real_measurement(self, monkeypatch):
        class _Healer:
            _diag_remediation_log = [{"action": "restart"}, {"action": "reload"}]

            def get_diagnostics_remediation_log(self):
                return list(self._diag_remediation_log)

        monkeypatch.setattr(diagnostics, "_get_healer", lambda: _Healer())
        answer = _call(diagnostics.get_remediation_log, {"limit": 50, "user": USER})

        assert answer["availability"] == "measured", answer
        assert answer["source"] == "healer", answer
        assert answer["total"] == 2, answer
        assert answer["unavailable_reason"] is None, answer

    def test_the_remediation_log_reads_the_store_when_the_healer_is_absent(self, the_store, monkeypatch):
        monkeypatch.setattr(diagnostics, "_get_healer", lambda: None)
        entry = {"action": "reload_config", "at": "2026-10-16T00:00:00+00:00"}
        the_store.set("heal:diagnostics:remediation_log", json.dumps([entry]))
        answer = _call(diagnostics.get_remediation_log, {"limit": 50, "user": USER})

        assert answer["source"] == "store", answer
        assert answer["availability"] == "measured", answer
        assert answer["entries"] == [entry], answer


# ── the download serves the cached artifact, and refuses when it cannot read it ──


def _streamed(response) -> bytes:
    """The body of a `StreamingResponse`, collected — `download_report` is a streaming route."""
    import asyncio

    async def collect() -> bytes:
        chunks = []
        async for chunk in response.body_iterator:
            chunks.append(chunk.encode() if isinstance(chunk, str) else chunk)
        return b"".join(chunks)

    return asyncio.run(collect())


class TestTheReportDownload:
    def test_the_cached_csv_is_streamed_when_the_store_answers(self, the_store):
        the_store.set("superadmin:report:data:r-1", "a,b\n1,2\n")
        response = asyncio_run_download("r-1")

        assert response.media_type == "text/csv"
        assert b"a,b" in _streamed(response)

    def test_a_substitute_holding_no_csv_is_not_answered_by_regenerating(self, substitute):
        # The cached artifact may exist in the real store; regenerating would hand the operator a
        # different document under the same name.
        exc = _raises(reporting.download_report, {"report_id": "r-1", "user": USER})

        assert exc.status_code == 503, exc.detail
        assert exc.detail["reason"] == "redis_substitute_not_connected", exc.detail

    def test_an_absent_csv_with_a_readable_store_regenerates_the_report(self, the_store):
        report = {"report_id": "r-1", "type": "user_summary", "period": "monthly"}
        the_store.set(reporting._REPORTS_KEY, json.dumps([report]))
        response = asyncio_run_download("r-1")

        assert response.media_type == "text/csv"
        assert _streamed(response), "a regenerated report must carry its rows"
