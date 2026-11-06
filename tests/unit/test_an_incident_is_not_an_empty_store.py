# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
tests/unit/test_an_incident_is_not_an_empty_store.py
====================================================

An alert history that cannot be read must not be reported as an alert history
that is empty, and a fired alert must be reachable as one incident — which is
what WP-12 added and what this file holds to.

The defect being guarded, measured live before it was fixed
-----------------------------------------------------------

`GET /api/superadmin/alerting/fired` read its history from
`cache.redis_client.get_sync_redis_client()`. When no Redis server answers,
that factory does not return `None`: it returns a **fakeredis instance** — an
in-process stand-in (deliberately, for development and CI, and 18 test files pin
that behaviour). So the endpoint answered:

    {"history": [], "total": 0}

with `availability: measured`. Against `REDIS_URL=redis://127.0.0.1:<closed
port>`, an operator was told *no alert has ever fired* when the truth was *the
alert store is not connected* — and the same run returned `404
unknown_incident` for `/alerting/fired/{event_id}`, which asserts the incident
does not exist.

`cache.redis_client.is_redis_substitute()` makes that substitution visible, and
the reader refuses to take a count out of an object that is not the store. The
`TestTheSubstituteCheckIsLoadBearing` class below pins the pre-fix behaviour so
the check cannot be quietly deleted.

What is stubbed, and what is not
--------------------------------

`ConnectedStore` stands in for a **live** Redis only so the suite does not need
one; it is detected as real for the same structural reason `redis.Redis` is (its
class does not come from the `fakeredis` package). The substitute path uses the
genuine `_get_or_create_fakeredis()` object, and the whole flow was also walked
against a real server and against a real dead one — see
`audit-2026-10/IMPLEMENTATION-BACKLOG.md`, WP-12.
"""

from __future__ import annotations

import json
import types

import pytest
from fastapi import HTTPException

from api.superadmin import alerting
from cache.redis_client import _get_or_create_fakeredis, is_redis_substitute


class ConnectedStore:
    """A client that is not the in-process substitute, holding ``mapping``.

    The `__module__` assignment is the whole point: `is_redis_substitute`
    decides structurally, by where the class comes from, so a stub claiming the
    `redis` package is indistinguishable from a connected `redis.Redis` here —
    which is exactly the property under test. It is not a claim that the live
    client behaves like this.
    """

    __module__ = "redis"

    def __init__(self, mapping: dict[str, str] | None = None) -> None:
        self.data: dict[str, str] = dict(mapping or {})
        self.set_calls: list[tuple[str, str]] = []

    def get(self, key: str):
        return self.data.get(key)

    def set(self, key: str, value: str, ex: int | None = None):  # noqa: ARG002
        self.data[key] = value
        self.set_calls.append((key, value))
        return True


def _user() -> types.SimpleNamespace:
    # `_log_superadmin_action` reads `user.sub`; nothing else about the token matters here.
    return types.SimpleNamespace(sub="test-superadmin")


def _install(monkeypatch, client):
    """Point every reader/writer at ``client`` for the duration of one test."""
    import cache.redis_client as redis_client

    monkeypatch.setattr(redis_client, "get_sync_redis_client", lambda: client, raising=True)
    return client


def _entry(event_id: str = "evt-1", rule_id: str = "ar_drawdown_10", **extra) -> dict:
    entry = {
        "event_id": event_id,
        "rule_id": rule_id,
        "rule_name": "Portfolio Drawdown > 10%",
        "severity": "critical",
        "detail": "measured drawdown 11.2% against a 10% threshold",
        "fired_at": "2026-10-13T04:23:58+00:00",
    }
    entry.update(extra)
    return entry


def _history_client(entries: list[dict]) -> ConnectedStore:
    return ConnectedStore({alerting._HISTORY_KEY: json.dumps(entries)})


def _silence_notifications(monkeypatch):
    """Keep the test-fire path from reaching a real notifier.

    `/rules/{id}/test` sends a notification when an engine is configured. No test
    here should depend on that, and none should be able to fire one.
    """
    import notifications

    monkeypatch.setattr(notifications, "get_alert_engine", lambda: None, raising=False)


# ── the substitution is detectable at all ─────────────────────────────────────


class TestTheSubstituteIsDistinguishable:
    def test_the_genuine_substitute_is_recognised(self):
        assert is_redis_substitute(_get_or_create_fakeredis()) is True

    def test_a_connected_client_is_not_a_substitute(self):
        assert is_redis_substitute(ConnectedStore()) is False

    def test_no_client_is_not_a_substitute(self):
        # `None` is a third state — "no Redis configured" — not a substitute.
        assert is_redis_substitute(None) is False

    def test_the_real_redis_client_class_is_not_a_substitute(self):
        import redis

        assert is_redis_substitute(redis.Redis(decode_responses=True)) is False


# ── reading: unreadable is not empty ──────────────────────────────────────────


class TestAnUnreadableStoreIsNotAnEmptyOne:
    async def test_the_reader_says_why_it_could_not_read(self, monkeypatch):
        _install(monkeypatch, _get_or_create_fakeredis())
        entries, unavailable = alerting._read_alert_history()
        assert entries == []
        assert unavailable == "redis_substitute_not_connected"

    async def test_the_list_reports_unavailable_rather_than_measured(
        self, monkeypatch
    ):
        _install(monkeypatch, _get_or_create_fakeredis())
        payload = await alerting.get_alert_history(
            severity=None, rule_id=None, limit=100, user=_user()
        )
        assert payload["availability"] == "unavailable"
        assert payload["measurement_status"] == "unmeasured"
        assert payload["unavailable_reason"] == "redis_substitute_not_connected"

    async def test_the_list_does_not_state_a_count_it_did_not_measure(
        self, monkeypatch
    ):
        # 0 here would read as "the store holds nothing"; the store was never read.
        _install(monkeypatch, _get_or_create_fakeredis())
        payload = await alerting.get_alert_history(
            severity=None, rule_id=None, limit=100, user=_user()
        )
        assert payload["total_unfiltered"] is None

    async def test_a_single_incident_is_503_not_404(self, monkeypatch):
        # 404 is a claim about the incident. The store is gone; nothing is claimed.
        _install(monkeypatch, _get_or_create_fakeredis())
        with pytest.raises(HTTPException) as caught:
            await alerting.get_fired_incident(
                event_id="anything", severity=None, rule_id=None, limit=100, user=_user()
            )
        assert caught.value.status_code == 503
        assert caught.value.detail["error"] == "alert_history_unavailable"
        assert caught.value.detail["reason"] == "redis_substitute_not_connected"
        assert "not a claim that it is absent" in caught.value.detail["note"]

    async def test_a_rules_incidents_are_503_not_an_empty_list(self, monkeypatch):
        _install(monkeypatch, _get_or_create_fakeredis())
        with pytest.raises(HTTPException) as caught:
            await alerting.get_rule_incidents(
                rule_id="ar_drawdown_10", limit=100, user=_user()
            )
        assert caught.value.status_code == 503
        assert caught.value.detail["reason"] == "redis_substitute_not_connected"

    async def test_a_corrupt_store_is_not_an_empty_store(self, monkeypatch):
        _install(monkeypatch, ConnectedStore({alerting._HISTORY_KEY: "{not json"}))
        entries, unavailable = alerting._read_alert_history()
        assert entries == []
        assert unavailable == "history_corrupt"

    async def test_a_store_holding_the_wrong_shape_is_not_an_empty_store(
        self, monkeypatch
    ):
        _install(monkeypatch, ConnectedStore({alerting._HISTORY_KEY: json.dumps({"a": 1})}))
        entries, unavailable = alerting._read_alert_history()
        assert entries == []
        assert unavailable == "history_not_a_list"

    async def test_a_connection_that_fails_mid_read_is_reported(self, monkeypatch):
        class Exploding(ConnectedStore):
            def get(self, key: str):
                raise ConnectionError("connection reset by peer")

        _install(monkeypatch, Exploding())
        entries, unavailable = alerting._read_alert_history()
        assert entries == []
        assert unavailable == "history_store_unreadable"

    async def test_no_client_configured_is_its_own_reason(self, monkeypatch):
        _install(monkeypatch, None)
        entries, unavailable = alerting._read_alert_history()
        assert entries == []
        assert unavailable == "redis_not_configured"


# ── writing: a firing that was not recorded must not look recorded ────────────


class TestAFiringThatWasNotRecordedSaysSo:
    async def test_the_writer_refuses_to_write_into_a_substitute(self, monkeypatch):
        fake = _install(monkeypatch, _get_or_create_fakeredis())
        recorded = alerting._append_alert_history("r1", "Rule", "critical", "detail")
        assert recorded is False
        # …and it did not sneak the entry into the substitute either.
        assert fake.get(alerting._HISTORY_KEY) is None

    async def test_the_test_fire_reports_that_no_incident_exists(self, monkeypatch):
        _install(monkeypatch, _get_or_create_fakeredis())
        _silence_notifications(monkeypatch)
        payload = await alerting.test_alert_rule(rule_id="ar_drawdown_10", user=_user())
        assert payload["ok"] is True
        assert payload["history_recorded"] is False
        assert "will not show this firing" in payload["history_note"]

    async def test_the_test_fire_reports_a_recorded_incident(self, monkeypatch):
        _install(monkeypatch, ConnectedStore())
        _silence_notifications(monkeypatch)
        payload = await alerting.test_alert_rule(rule_id="ar_drawdown_10", user=_user())
        assert payload["history_recorded"] is True
        assert payload["history_note"] is None

    async def test_a_recorded_firing_is_then_readable_as_an_incident(
        self, monkeypatch
    ):
        # End to end over one store: fire, then read the incident that fire created.
        store = _install(monkeypatch, ConnectedStore())
        _silence_notifications(monkeypatch)
        fired = await alerting.test_alert_rule(rule_id="ar_drawdown_10", user=_user())
        assert fired["history_recorded"] is True

        written = json.loads(store.get(alerting._HISTORY_KEY))
        assert len(written) == 1
        incident_id = written[0]["event_id"]

        payload = await alerting.get_fired_incident(
            event_id=incident_id, severity=None, rule_id=None, limit=100, user=_user()
        )
        assert payload["incident"]["event_id"] == incident_id
        assert payload["rule_state"] == "found"
        assert payload["rule"]["rule_id"] == "ar_drawdown_10"


# ── the read path over a store that answers ───────────────────────────────────


class TestTheIncidentView:
    async def test_the_incident_carries_its_rule_and_its_scope(self, monkeypatch):
        _install(monkeypatch, _history_client([_entry()]))
        payload = await alerting.get_fired_incident(
            event_id="evt-1",
            severity="critical",
            rule_id="ar_drawdown_10",
            limit=25,
            user=_user(),
        )
        assert payload["incident_id"] == "evt-1"
        assert payload["id_origin"] == "stored"
        assert payload["rule_state"] == "found"
        # The scope is echoed, so the list the operator came from can be restored.
        assert payload["scope"] == {
            "severity": "critical",
            "rule_id": "ar_drawdown_10",
            "limit": 25,
        }

    async def test_what_the_platform_does_not_record_is_named(self, monkeypatch):
        _install(monkeypatch, _history_client([_entry()]))
        payload = await alerting.get_fired_incident(
            event_id="evt-1", severity=None, rule_id=None, limit=100, user=_user()
        )
        # The alert writer records no trace id, and the response says so instead
        # of leaving a reader to guess whether a link is missing or the trace is.
        assert "trace_id" in payload["unstated"]
        assert payload["trace"]["trace_id"] is None
        assert "no trace or correlation id" in payload["trace"]["reason"]

    async def test_a_recorded_trace_id_is_passed_through_and_not_listed_unstated(
        self, monkeypatch
    ):
        _install(monkeypatch, _history_client([_entry(trace_id="4bf92f3577b34da6")]))
        payload = await alerting.get_fired_incident(
            event_id="evt-1", severity=None, rule_id=None, limit=100, user=_user()
        )
        assert payload["trace"]["trace_id"] == "4bf92f3577b34da6"
        assert payload["trace"]["reason"] is None
        assert "trace_id" not in payload["unstated"]

    async def test_a_deleted_rule_is_not_a_missing_incident(self, monkeypatch):
        # A fired alert outlives the rule that produced it. The incident stays
        # readable; only the rule is absent, and it says which of the two it is.
        _install(monkeypatch, _history_client([_entry(rule_id="ar_rule_deleted_last_month")]))
        payload = await alerting.get_fired_incident(
            event_id="evt-1", severity=None, rule_id=None, limit=100, user=_user()
        )
        assert payload["rule"] is None
        assert payload["rule_state"] == "not_found"
        assert payload["rule_id"] == "ar_rule_deleted_last_month"

    async def test_an_unknown_incident_lists_what_is_known(self, monkeypatch):
        _install(monkeypatch, _history_client([_entry("evt-1"), _entry("evt-2")]))
        with pytest.raises(HTTPException) as caught:
            await alerting.get_fired_incident(
                event_id="evt-9", severity=None, rule_id=None, limit=100, user=_user()
            )
        assert caught.value.status_code == 404
        assert caught.value.detail["error"] == "unknown_incident"
        assert caught.value.detail["known_incident_count"] == 2
        assert set(caught.value.detail["known_incident_ids"]) == {"evt-1", "evt-2"}

    async def test_an_entry_with_no_stored_id_still_gets_a_stable_one(self, monkeypatch):
        entry = _entry()
        del entry["event_id"]
        _install(monkeypatch, _history_client([entry]))
        first = await alerting.get_alert_history(
            severity=None, rule_id=None, limit=100, user=_user()
        )
        second = await alerting.get_alert_history(
            severity=None, rule_id=None, limit=100, user=_user()
        )
        got = first["fired"][0]
        # Derived, always the same, and labelled as derived rather than presented
        # as the durable id it is not.
        assert got["event_id"].startswith("derived-")
        assert got["id_origin"] == "derived_from_content"
        assert got["event_id"] == second["fired"][0]["event_id"]


class TestTheReverseLink:
    async def test_a_rules_incidents_come_back(self, monkeypatch):
        _install(
            monkeypatch,
            _history_client(
                [
                    _entry("evt-1", rule_id="ar_drawdown_10"),
                    _entry("evt-2", rule_id="ar_something_else"),
                    _entry("evt-3", rule_id="ar_drawdown_10"),
                ]
            ),
        )
        payload = await alerting.get_rule_incidents(
            rule_id="ar_drawdown_10", limit=100, user=_user()
        )
        assert [i["event_id"] for i in payload["incidents"]] == ["evt-1", "evt-3"]
        assert payload["total"] == 2
        assert payload["total_matching"] == 2

    async def test_a_disagreement_between_the_counter_and_the_history_is_surfaced(
        self, monkeypatch
    ):
        # `fire_count` lives on the rule and the firings live in the history; they
        # are written separately, so they can disagree. Saying so beats showing a
        # count that the list beneath it contradicts.
        store = ConnectedStore(
            {
                alerting._RULES_KEY: json.dumps(
                    [
                        {
                            "rule_id": "ar_drawdown_10",
                            "name": "Portfolio Drawdown > 10%",
                            "condition": "drawdown_pct > 0.10",
                            "severity": "critical",
                            "enabled": True,
                            "channels": [],
                            "last_fired": None,
                            "fire_count": 7,
                            "created_at": "2026-10-01T00:00:00+00:00",
                        }
                    ]
                ),
                alerting._HISTORY_KEY: json.dumps([_entry("evt-1")]),
            }
        )
        _install(monkeypatch, store)
        payload = await alerting.get_rule_incidents(
            rule_id="ar_drawdown_10", limit=100, user=_user()
        )
        assert payload["rule_fire_count"] == 7
        assert payload["total"] == 1
        assert payload["fire_count_disagrees_with_history"] is True

    async def test_an_unknown_rule_lists_the_rules_that_exist(self, monkeypatch):
        _install(monkeypatch, _history_client([]))
        with pytest.raises(HTTPException) as caught:
            await alerting.get_rule_incidents(rule_id="nope", limit=100, user=_user())
        assert caught.value.status_code == 404
        assert caught.value.detail["error"] == "unknown_rule"
        assert "ar_drawdown_10" in caught.value.detail["known_rule_ids"]


class TestTheListScope:
    async def test_filtering_changes_what_total_counts(self, monkeypatch):
        # The row count the operator sees must equal the count the server
        # filtered — the `138`-against-`3` defect this repository has fixed twice.
        _install(
            monkeypatch,
            _history_client(
                [
                    _entry("evt-1", severity="critical"),
                    _entry("evt-2", severity="warning"),
                    _entry("evt-3", severity="warning"),
                ]
            ),
        )
        payload = await alerting.get_alert_history(
            severity="warning", rule_id=None, limit=100, user=_user()
        )
        assert payload["total"] == 2
        assert payload["total_unfiltered"] == 3
        assert {e["event_id"] for e in payload["fired"]} == {"evt-2", "evt-3"}
        assert payload["scope"]["severity"] == "warning"

    async def test_limit_bounds_the_rows_without_hiding_the_store_size(
        self, monkeypatch
    ):
        _install(
            monkeypatch,
            _history_client([_entry(f"evt-{i}") for i in range(10)]),
        )
        payload = await alerting.get_alert_history(
            severity=None, rule_id=None, limit=3, user=_user()
        )
        assert len(payload["fired"]) == 3
        assert payload["total"] == 3
        assert payload["total_unfiltered"] == 10

    async def test_the_keys_the_existing_frontend_reads_are_unchanged(
        self, monkeypatch
    ):
        _install(monkeypatch, _history_client([_entry()]))
        payload = await alerting.get_alert_history(
            severity=None, rule_id=None, limit=100, user=_user()
        )
        # `history`, `fired` and `total` are what /superadmin already reads.
        assert payload["history"] == payload["fired"]
        assert payload["total"] == len(payload["history"]) == 1


class TestTheSubstituteCheckIsLoadBearing:
    """The pre-fix behaviour, pinned, so deleting the check cannot be silent.

    With `is_redis_substitute` answering `False` — which is what the code did
    before WP-12, by never asking — the substitute is read as a real, empty
    store and the endpoint states measurements nobody made. This is the defect as
    measured live on a server started with a closed-port `REDIS_URL`.
    """

    async def test_without_the_check_the_endpoint_asserts_a_measurement(
        self, monkeypatch
    ):
        import cache.redis_client as redis_client

        _install(monkeypatch, _get_or_create_fakeredis())
        monkeypatch.setattr(redis_client, "is_redis_substitute", lambda client: False)
        monkeypatch.setattr(alerting, "is_redis_substitute", None, raising=False)

        payload = await alerting.get_alert_history(
            severity=None, rule_id=None, limit=100, user=_user()
        )
        # The exact pre-fix response: "measured", and zero alerts.
        assert payload["availability"] == "measured"
        assert payload["unavailable_reason"] is None
        assert payload["total"] == 0
        assert payload["total_unfiltered"] == 0
        assert payload["fired"] == []

    async def test_without_the_check_an_unknown_incident_is_404(self, monkeypatch):
        import cache.redis_client as redis_client

        _install(monkeypatch, _get_or_create_fakeredis())
        monkeypatch.setattr(redis_client, "is_redis_substitute", lambda client: False)

        with pytest.raises(HTTPException) as caught:
            await alerting.get_fired_incident(
                event_id="evt-1", severity=None, rule_id=None, limit=100, user=_user()
            )
        # 404 unknown_incident, out of a store that was never connected.
        assert caught.value.status_code == 404
        assert caught.value.detail["error"] == "unknown_incident"
