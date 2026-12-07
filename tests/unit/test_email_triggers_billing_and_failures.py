"""Billing emails and the failure paths of `notifications.email_triggers._send`.

`_send` promises it never raises: a failed email must not take down the trading or
billing path that asked for it. These tests pin that promise on the branches the
trade/report/halt tests do not reach, and that each billing email names the template
and the facts the customer needs (plan, amount, access window).
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from notifications import email_triggers as et


@pytest.fixture
def captured(monkeypatch):
    calls: list[dict] = []

    def fake_send(to, subject, template, **context):
        calls.append({"to": to, "subject": subject, "template": template, **context})
        return True

    monkeypatch.setattr(et, "_send", fake_send)
    return calls


def test_payment_confirmation_names_plan_amount_and_access(captured):
    assert et.send_payment_confirmation_email(
        "professional", 49.0, currency="EUR", invoice_id="inv-1", access_code="AC-9", expires_at="2027-01-01", to="a@x"
    )
    call = captured[0]
    assert call["template"] == "payment_confirmation.html"
    assert "professional".lower() in call["subject"].lower()
    assert "49" in call["subject"]
    assert call["to"] == "a@x"


def test_subscription_cancelled_names_the_access_window(captured):
    assert et.send_subscription_cancelled_email("starter", "2027-02-01", data_deleted_at="2027-03-01", to="b@x")
    call = captured[0]
    assert call["template"] == "subscription_cancelled.html"
    assert "2027-02-01" in str(call.values())


def test_subscription_renewal_names_amount_and_next_date(captured):
    assert et.send_subscription_renewal_email("professional", 99.5, currency="USD", next_renewal="2027-04-01", to="c@x")
    call = captured[0]
    assert call["template"] == "subscription_renewal.html"
    assert "2027-04-01" in str(call.values())


def test_trial_expiry_warning_names_days_left(captured):
    assert et.send_trial_expiry_warning_email(3, to="d@x")
    call = captured[0]
    assert call["template"] == "trial_expiry_warning.html"
    assert "3" in call["subject"]


def test_a_channel_that_raises_is_reported_as_not_sent(monkeypatch, caplog):
    channel = MagicMock()
    channel.send_email_async.side_effect = RuntimeError("smtp down")
    monkeypatch.setattr(et, "_get_email_channel", lambda: channel)
    assert et._send("ops@x", "subject", "risk_halt.html") is False
    assert any("send failed" in r.getMessage() for r in caplog.records)


def test_a_failed_synchronous_send_returns_false_not_true(monkeypatch):
    async def refused(*_a, **_k):
        return False

    channel = MagicMock()
    channel.send_email_async.side_effect = refused
    monkeypatch.setattr(et, "_get_email_channel", lambda: channel)
    assert et._send("ops@x", "subject", "risk_halt.html") is False


def test_the_channel_lookup_degrades_to_none(monkeypatch):
    from notifications import manager

    class Broken:
        @staticmethod
        def get_instance():
            raise RuntimeError("no manager")

    monkeypatch.setattr(manager, "NotificationManager", Broken)
    assert et._get_email_channel() is None
