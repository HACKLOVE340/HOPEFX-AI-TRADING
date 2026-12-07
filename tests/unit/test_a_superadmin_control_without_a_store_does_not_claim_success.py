# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
A superadmin control with no store must not report that it acted (F-50).

`audit-2026-10/probe_redis_substitute_readers.py` measured this class on 2026-10-16: of 109 call sites
of the synchronous Redis factory across 25 modules, **21 answered `ok: True` on the path where nothing
had been written**. The worst of them are safety and security controls — `block_ip` reported
`{"ok": true, "ip": ...}` with no store (the IP is not blocked), `revoke_api_key` reported `{"ok": true}`
(the key is still live), `max_risk_override` and the hedge controls reported a risk posture that had not
changed, `set_user_flag_override` reported a per-user override that does not exist.

The root remedy was already in place: outside `development` the in-process `fakeredis` substitute is
refused and the factory answers `None`. These endpoints then reported success anyway. They now go through
`api/superadmin/_store.py`, which returns the refusal (`{"ok": false, "error": "redis_unavailable",
"control": ...}`) in the same body-level shape their own `except` branches already used, so a caller that
handles a failed control handles this one.

The tests below drive EVERY repaired endpoint, twice: once with the store absent, where each must refuse
and must not contain the claim it used to make, and once with the store present, where each must behave
as it did before — a repair that breaks the working path is not a repair. The two endpoints whose effect
really does happen without a store (the antivirus scan runs, the WebSocket probe measures the server) are
pinned separately: they keep their result and say that the record was not stored.
"""

from __future__ import annotations

import asyncio
import inspect
import json
from types import SimpleNamespace

import fakeredis
import pytest
from fastapi import HTTPException

from api.superadmin import (
    broker_management,
    compliance,
    feature_flags,
    gdpr,
    nuclear_controls,
    platform,
    rate_limiting,
    reliability,
    reporting,
    risk_management,
    security,
    security_infra,
)
from api.superadmin import _shared as shared

USER = SimpleNamespace(sub="test-superadmin")

#: (label, the endpoint, the arguments a real caller passes, the claim it must NOT make when there is
#: no store). Every entry is a site the census classified `claims-success`.
REPAIRED: list[tuple[str, object, dict, str]] = [
    (
        "block_ip",
        security.block_ip,
        {"body": shared.BlockIPBody(ip="203.0.113.9"), "user": USER},
        "ip",
    ),
    ("unblock_ip", security.unblock_ip, {"ip": "203.0.113.9", "user": USER}, "ip"),
    (
        "set_user_flag_override",
        feature_flags.set_user_flag_override,
        {
            "target_user_id": "u-1",
            "flag_name": "new_engine",
            "body": shared.SetUserFlagOverrideBody(enabled=True),
            "user": USER,
        },
        "ok",
    ),
    (
        "add_waf_rule",
        security_infra.add_waf_rule,
        {"body": {"name": "r", "pattern": "x"}, "user": USER},
        "rule",
    ),
    ("revoke_api_key", security_infra.revoke_api_key, {"key_id": "k-1", "body": {}, "user": USER}, "ok"),
    ("rotate_hsm_key", security_infra.rotate_hsm_key, {"key_id": "k-1", "user": USER}, "new_ref"),
    (
        "max_risk_override",
        nuclear_controls.max_risk_override,
        {"body": {"max_risk_pct": 1.0}, "user": USER},
        "override",
    ),
    ("activate_hedge", nuclear_controls.activate_hedge, {"body": {"instrument": "XAUUSD"}, "user": USER}, "ok"),
    ("deactivate_hedge", nuclear_controls.deactivate_hedge, {"user": USER}, "ok"),
    (
        "clear_sanctions_hit",
        compliance.clear_sanctions_hit,
        {"hit_id": "h-1", "user": USER},
        "ok",
    ),
    (
        "trigger_regulatory_report",
        compliance.trigger_regulatory_report,
        {"body": {"report_type": "monthly"}, "user": USER},
        "report_id",
    ),
    (
        "update_retention_policies",
        gdpr.update_retention_policies,
        {"body": {"audit_days": 30}, "user": USER},
        "ok",
    ),
    (
        "update_broker_routing",
        broker_management.update_broker_routing,
        {"body": {"routing_mode": "auto"}, "user": USER},
        "ok",
    ),
    (
        "broadcast_message",
        platform.broadcast_message,
        {"body": shared.BroadcastBody(title="t", body="b"), "user": USER},
        "ok",
    ),
    (
        "reset_rate_limit_counter",
        rate_limiting.reset_rate_limit_counter,
        {"rule_id": "r-1", "user": USER},
        "ok",
    ),
    (
        "record_reliability_snapshot",
        reliability.record_reliability_snapshot,
        {"user": USER},
        "snapshot",
    ),
    ("generate_report", reporting.generate_report, {"body": {}, "user": USER}, "report"),
    ("run_stress_test", risk_management.run_stress_test, {"body": {}, "user": USER}, "results"),
]

#: NOT in the table above: `reporting.delete_report`. It is the same defect one layer down — it reads
#: the report list, and with no store `_load_reports()` answers `[]`, so the endpoint raises **404
#: "Report not found"** and never reaches its write. That is the reader class (the original F-50
#: measurement is a 404 issued out of an empty store), so it is repaired with the readers, not pinned
#: here as if the 404 were the right answer.

#: The subset whose success does not depend on data already in the store, so "it still works" can be
#: asserted outright when a store is present.
SUCCEEDS_OUTRIGHT = {
    "block_ip",
    "unblock_ip",
    "set_user_flag_override",
    "add_waf_rule",
    "rotate_hsm_key",
    "max_risk_override",
    "deactivate_hedge",  # with nothing active, closing "succeeded" truthfully
    "reset_rate_limit_counter",
    "broadcast_message",
}

#: Controls whose `ok` depends on something beyond the store, so "a store is present" is not yet a
#: reason to expect success. `activate_hedge` is here because it was taken out of the set above on
#: purpose: its `ok` now means **the venue took the hedge order** (`risk_orchestrator.activate_hedge_mode`
#: returned True), which no unit test can arrange without a broker. The old expectation — `ok: true`
#: whenever a Redis answered — was only ever true because the route had stopped looking at the
#: venue at all; see `tests/unit/test_nuclear_controls_report_the_venue_not_the_flag.py`.
#: This is not the test being relaxed: the same call must now refuse, and does.
NEEDS_MORE_THAN_A_STORE = {"activate_hedge"}


def _call(endpoint: object, kwargs: dict) -> dict:
    result = endpoint(**kwargs)  # type: ignore[operator]
    if inspect.isawaitable(result):
        result = asyncio.run(result)
    assert isinstance(result, dict), result
    return result


@pytest.fixture
def no_store(monkeypatch: pytest.MonkeyPatch) -> None:
    """No store at all — what every non-development environment with a dead Redis gets."""
    from cache import redis_client

    monkeypatch.setattr(redis_client, "get_sync_redis_client", lambda *a, **k: None)


@pytest.fixture
def the_store(monkeypatch: pytest.MonkeyPatch):
    """A working store, so the same endpoints can be shown to still work.

    A fakeredis **subclass claiming the `redis` package** — the same device, for the same reason, as
    `tests/unit/test_an_incident_is_not_an_empty_store.py::ConnectedStore`: `is_redis_substitute()`
    decides by where the class comes from, the readers refuse the genuine in-process substitute (an
    absence read out of it is not a measurement), and this fixture is about what a reader does with a
    store that *did* answer. The substitute refusal itself is pinned in its own file.
    """

    class _ConnectedFakeredis(fakeredis.FakeRedis):
        __module__ = "redis"

    from cache import redis_client

    client = _ConnectedFakeredis(decode_responses=True)
    monkeypatch.setattr(redis_client, "get_sync_redis_client", lambda *a, **k: client)
    return client


# ── the refusal ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("label", "endpoint", "kwargs", "claim"), REPAIRED, ids=[c[0] for c in REPAIRED])
def test_a_control_without_a_store_refuses_instead_of_claiming(
    label: str, endpoint: object, kwargs: dict, claim: str, no_store: None
) -> None:
    answer = _call(endpoint, kwargs)

    assert answer["ok"] is False, f"{label} still reports success: {answer}"
    assert answer["error"] == "redis_unavailable", answer
    assert answer["control"] == label, f"{label} names the wrong control: {answer}"
    assert not answer.get(claim), f"{label} still carries a truthy {claim!r} in its refusal: {answer}"


@pytest.mark.parametrize(("label", "endpoint", "kwargs", "claim"), REPAIRED, ids=[c[0] for c in REPAIRED])
def test_the_refusal_says_nothing_was_written(
    label: str, endpoint: object, kwargs: dict, claim: str, no_store: None
) -> None:
    detail = _call(endpoint, kwargs)["detail"]

    assert label in detail, detail
    assert "NOT applied" in detail or "NOT stored" in detail, detail
    assert "do not read this as an empty result" in detail, detail


# ── the working path is unchanged ────────────────────────────────────────────


@pytest.mark.parametrize(("label", "endpoint", "kwargs", "claim"), REPAIRED, ids=[c[0] for c in REPAIRED])
def test_with_a_store_present_nothing_refuses(
    label: str, endpoint: object, kwargs: dict, claim: str, the_store: object
) -> None:
    """A repair that breaks the path that worked is not a repair."""
    if label in NEEDS_MORE_THAN_A_STORE:
        # The call has to be made inside the guard: this endpoint now raises where it used to
        # return, and `answer = _call(...)` above would have propagated the refusal out of the
        # test before any assertion ran.
        #
        # A refusal is allowed here, but only in the specific shape that says why: the store is
        # not the problem, the collaborator is. Anything else is the old silent success.
        with pytest.raises(HTTPException) as exc:
            _call(endpoint, kwargs)
        assert exc.value.status_code == 503, exc.value.detail
        detail = exc.value.detail
        assert "redis_unavailable" not in json.dumps(detail, default=str), detail
        assert detail["legs"]["state"] == "not_written", f"{label} wrote its flag without acting: {detail}"
        return

    answer = _call(endpoint, kwargs)

    assert "redis_unavailable" not in json.dumps(answer), f"{label}: {answer}"
    if label in SUCCEEDS_OUTRIGHT:
        assert answer.get("ok") is True, f"{label} no longer succeeds: {answer}"


def test_the_same_control_acts_and_then_refuses_when_the_store_goes(the_store: object) -> None:
    """End to end on one control: the write lands, and the same call refuses without a store."""
    from cache import redis_client

    body = shared.BlockIPBody(ip="198.51.100.7")
    assert _call(security.block_ip, {"body": body, "user": USER})["ok"] is True
    assert the_store.hgetall("superadmin:blocked_ips"), "the block must have been written"

    original = redis_client.get_sync_redis_client
    redis_client.get_sync_redis_client = lambda *a, **k: None
    try:
        refused = _call(security.block_ip, {"body": body, "user": USER})
    finally:
        redis_client.get_sync_redis_client = original

    assert refused["ok"] is False and refused["error"] == "redis_unavailable"
    assert "198.51.100.7" not in json.dumps(refused)


# ── the two that really do the work without a store ──────────────────────────


def test_the_antivirus_scan_runs_and_says_its_record_was_not_stored(no_store: None) -> None:
    """The scan is ClamAV's result, not a store's; only the RECORD is missing."""
    answer = _call(security_infra.trigger_antivirus_scan, {"user": USER})

    assert answer["ok"] is True, "the scan result is real and must not be withheld"
    assert answer["result"]["stored"] is False
    assert answer["result"]["store_error"] == "redis_unavailable"
    assert "NOT recorded" in answer["result"]["store_detail"]


def test_the_antivirus_scan_records_its_status_when_the_store_is_there(the_store: object) -> None:
    answer = _call(security_infra.trigger_antivirus_scan, {"user": USER})

    assert answer["result"]["stored"] is True
    assert "store_error" not in answer["result"]
    assert the_store.get("superadmin:security_infra:av_status"), "the status must be readable afterwards"


# ── the helper itself ────────────────────────────────────────────────────────


def test_the_helper_never_invents_a_store() -> None:
    from api.superadmin._store import store_unavailable, sync_store

    assert callable(sync_store)
    refusal = store_unavailable("block_ip")
    assert refusal["ok"] is False and refusal["error"] == "redis_unavailable"
    assert "block_ip" in refusal["detail"]
