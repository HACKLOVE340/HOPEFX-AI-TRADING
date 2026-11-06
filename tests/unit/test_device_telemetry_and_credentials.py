# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
tests/unit/test_device_telemetry_and_credentials.py
===================================================

DEV-006 and DEV-019: a reading either carries its provenance, or it says it has
none — and a credential never leaves the process it belongs to.

Telemetry contract:

    an unmeasured value is ``None`` with a state of ``unmeasured``. It is never
    zero, never a default, and never an empty string that a chart can plot.

Credential contract:

    secrets are referenced by path, resolved at the point of use, redacted from
    everything that leaves the subsystem, and refused outside the scope they
    were issued for.

The cases that matter, each of which has bitten a real integration:

* a sensor that stops answering must read "unmeasured" — not 0 °C, which looks
  like a cold room;
* a battery at 0 % is a *measured* zero and must survive as one;
* a device whose clock is ahead must be flagged, not silently trusted, because
  every staleness decision depends on that timestamp;
* a burst of buffered readings arriving after a reconnect must not let an old
  value overwrite a new one, and exact duplicates must collapse;
* a token passed in a device payload must not appear in an audit row, a log
  field or an API response — checked by shape as well as by field name.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from devices.credentials import (
    CredentialRef,
    RevokedCredentialError,
    ScopeViolation,
    assert_scope,
    audit_row,
    leaked_secrets,
    redact,
    resolve,
    rotation_due,
)
from devices.telemetry import Delivery, Freshness, Reading, TelemetryStore, evaluate

NOW = datetime(2026, 10, 13, 12, 0, tzinfo=timezone.utc)


# ── Telemetry: absent is absent ──────────────────────────────────────────────


@pytest.mark.unit
def test_a_metric_never_reported_is_unmeasured_not_zero() -> None:
    store = TelemetryStore()
    rows = store.snapshot("kitchen:light", ["brightness_pct", "power_w"], now=NOW)
    for row in rows:
        assert row["value"] is None
        assert row["unit"] is None
        assert row["state"] == "unmeasured"
        assert row["freshness"] == Freshness.UNMEASURED.value
        assert row["age_seconds"] is None
        assert "never reported" in row["note"]


@pytest.mark.unit
def test_a_measured_zero_survives_as_a_measured_zero() -> None:
    """0 % brightness and a missing brightness must not render the same."""
    store = TelemetryStore()
    store.ingest(
        Reading("kitchen:light", "brightness_pct", 0, "%", NOW - timedelta(seconds=5), NOW, "device"), now=NOW
    )
    row = store.snapshot("kitchen:light", ["brightness_pct"], now=NOW)[0]
    assert row["value"] == 0
    assert row["state"] == "measured"
    assert row["freshness"] == Freshness.FRESH.value


@pytest.mark.unit
def test_a_device_that_answers_without_a_value_is_unmeasured_with_a_reason() -> None:
    store = TelemetryStore()
    store.ingest(
        Reading("kitchen:light", "power_w", None, "W", NOW - timedelta(seconds=2), NOW, "device"), now=NOW
    )
    row = store.snapshot("kitchen:light", ["power_w"], now=NOW)[0]
    assert row["value"] is None
    assert row["state"] == "unmeasured"
    assert "reported no value" in row["note"]


@pytest.mark.unit
def test_a_reading_with_no_observation_time_is_rejected() -> None:
    store = TelemetryStore()
    m = store.ingest(Reading("kitchen:light", "power_w", 5.0, "W", None, NOW, "gateway"), now=NOW)
    assert m.delivery is Delivery.REJECTED
    assert m.freshness is Freshness.UNMEASURED
    assert "cannot be dated" in m.note


@pytest.mark.unit
def test_a_future_timestamp_is_flagged_rather_than_trusted() -> None:
    m = evaluate(
        Reading("kitchen:light", "power_w", 5.0, "W", NOW + timedelta(seconds=90), NOW, "device"), now=NOW
    )
    assert m.freshness is Freshness.IMPLAUSIBLE_CLOCK
    assert m.age_seconds == -90
    assert "in the future" in m.note


@pytest.mark.unit
def test_a_stale_reading_stays_visible_and_is_labelled_stale() -> None:
    store = TelemetryStore(stale_after=timedelta(minutes=5))
    store.ingest(
        Reading("kitchen:light", "power_w", 11.0, "W", NOW - timedelta(minutes=9), NOW, "device"), now=NOW
    )
    row = store.snapshot("kitchen:light", ["power_w"], now=NOW)[0]
    assert row["freshness"] == Freshness.STALE.value
    assert row["value"] == 11.0, "a stale reading is still the last known value and must be shown as such"
    assert row["age_seconds"] == 540


@pytest.mark.unit
def test_an_older_buffered_reading_cannot_overwrite_a_newer_one() -> None:
    store = TelemetryStore()
    store.ingest(Reading("d", "t", 21.0, "°C", NOW - timedelta(seconds=10), NOW, "device"), now=NOW)
    late = store.ingest(Reading("d", "t", 19.0, "°C", NOW - timedelta(seconds=300), NOW, "gateway-buffer"), now=NOW)
    assert late.delivery is Delivery.SUPERSEDED
    assert store.snapshot("d", ["t"], now=NOW)[0]["value"] == 21.0
    assert store.counters_as_dict()["superseded"] == 1


@pytest.mark.unit
def test_an_exact_duplicate_collapses_and_is_counted() -> None:
    store = TelemetryStore()
    at = NOW - timedelta(seconds=5)
    store.ingest(Reading("d", "t", 21.0, "°C", at, NOW, "device"), now=NOW)
    again = store.ingest(Reading("d", "t", 21.0, "°C", at, NOW, "device"), now=NOW)
    assert again.delivery is Delivery.DUPLICATE
    assert store.counters_as_dict()["duplicate"] == 1
    # The history is a history of *observations*, not of deliveries. A second
    # arrival of the same observation adds no fact; counting it is the audit's
    # job, and the counter above is where that lives. (An earlier version of this
    # test asserted two rows here — that was the test being wrong, not the store.)
    assert len(store.history[("d", "t")]) == 1
    assert store.counters_as_dict()["accepted"] == 1


@pytest.mark.unit
def test_the_snapshot_carries_unit_source_and_both_timestamps() -> None:
    store = TelemetryStore()
    received = NOW + timedelta(seconds=1)
    store.ingest(
        Reading("d", "t", 20.5, "°C", NOW, received, "gateway:home", quality="reported"), now=NOW + timedelta(seconds=2)
    )
    row = store.snapshot("d", ["t"], now=NOW + timedelta(seconds=2))[0]
    assert row["unit"] == "°C"
    assert row["source"] == "gateway:home"
    assert row["observed_at"] == NOW.isoformat()
    assert row["received_at"] == received.isoformat()
    assert row["quality"] == "reported"


# ── Credentials ──────────────────────────────────────────────────────────────


@pytest.mark.unit
def test_a_secret_is_redacted_by_field_name() -> None:
    payload = {"device_id": "kitchen:light", "access_token": "abc123", "settings": {"api_key": "k-1"}}
    out = redact(payload)
    assert out["device_id"] == "kitchen:light"
    assert out["access_token"] == "[redacted]"
    assert out["settings"]["api_key"] == "[redacted]"


@pytest.mark.unit
def test_a_secret_is_redacted_by_shape_even_under_an_innocent_name() -> None:
    """Vendor payloads leak where their field names do not admit it."""
    payload = {"note": "Bearer eyJhbGciOiJIUzI1NiJ9.abcdefghij.klmnopqrst", "digest": "a" * 70}
    out = redact(payload)
    assert "eyJhbGciOiJIUzI1NiJ9" not in out["note"]
    assert "[redacted]" in out["note"]
    assert out["digest"] == "[redacted]"


@pytest.mark.unit
def test_redaction_reaches_into_nested_lists() -> None:
    payload = {"devices": [{"id": "a", "secret": "s"}, {"id": "b", "password": "p"}]}
    out = redact(payload)
    assert out["devices"][0]["secret"] == "[redacted]"
    assert out["devices"][1]["password"] == "[redacted]"
    assert out["devices"][0]["id"] == "a"


@pytest.mark.unit
def test_the_leak_detector_finds_what_redaction_would_remove() -> None:
    payload = {"ok": True, "nested": {"authorization": "Bearer abcdefghijklmnop"}, "list": ["fine", "ghp_" + "x" * 20]}
    leaks = leaked_secrets(payload)
    assert any("authorization" in p for p in leaks)
    assert redact(payload)["nested"]["authorization"] == "[redacted]"


@pytest.mark.unit
def test_a_redacted_audit_row_names_the_actor_device_action_and_result() -> None:
    row = audit_row(
        actor="alice",
        device_id="front:door",
        action="unlock",
        result="refused: sensitive_operation_not_confirmed",
        payload={"confirmation": "", "token": "t-1"},
        at=NOW,
    )
    assert row["actor"] == "alice"
    assert row["device_id"] == "front:door"
    assert row["result"].startswith("refused")
    assert row["payload"]["token"] == "[redacted]"
    assert row["at"] == NOW.isoformat()


@pytest.mark.unit
def test_a_credential_presented_for_another_device_is_refused() -> None:
    ref = CredentialRef("vault://devices/gw-home", "gw-home", "alice", ("control",), NOW)
    with pytest.raises(ScopeViolation):
        assert_scope(ref, device_id="gw-other", owner="alice")


@pytest.mark.unit
def test_a_credential_presented_by_another_account_is_refused() -> None:
    ref = CredentialRef("vault://devices/gw-home", "gw-home", "alice", ("control",), NOW)
    with pytest.raises(ScopeViolation):
        assert_scope(ref, device_id="gw-home", owner="bob")


@pytest.mark.unit
def test_a_revoked_credential_fails_differently_from_a_scoped_one() -> None:
    ref = CredentialRef(
        "vault://devices/gw-home", "gw-home", "alice", ("control",), NOW, revoked_at=NOW - timedelta(days=1)
    )
    with pytest.raises(RevokedCredentialError):
        assert_scope(ref, device_id="gw-home", owner="alice")


@pytest.mark.unit
def test_resolution_happens_only_after_the_scope_check() -> None:
    ref = CredentialRef("vault://devices/gw-home", "gw-home", "alice", ("control",), NOW)
    calls: list[str] = []

    def resolver(path: str) -> str:
        calls.append(path)
        return "the-secret"

    assert resolve(ref, device_id="gw-home", owner="alice", resolver=resolver) == "the-secret"
    assert calls == ["vault://devices/gw-home"]

    with pytest.raises(ScopeViolation):
        resolve(ref, device_id="gw-home", owner="mallory", resolver=resolver)
    assert calls == ["vault://devices/gw-home"], "a refused resolution must not touch the vault"


@pytest.mark.unit
def test_the_credential_view_never_contains_the_secret() -> None:
    ref = CredentialRef("vault://devices/gw-home", "gw-home", "alice", ("control",), NOW, fingerprint="ab12cd34")
    row = ref.as_dict()
    assert row["fingerprint"] == "ab12cd34"
    assert "the-secret" not in str(row)
    assert row["state"] == "active"


@pytest.mark.unit
def test_rotation_names_the_credentials_that_are_due() -> None:
    old = CredentialRef("vault://devices/a", "a", "alice", ("control",), NOW - timedelta(days=120))
    young = CredentialRef("vault://devices/b", "b", "alice", ("control",), NOW - timedelta(days=3))
    due = rotation_due([old, young], now=NOW, days=90)
    assert len(due) == 1 and "vault://devices/a" in due[0]
