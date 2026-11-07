# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
tests/unit/test_an_acknowledgement_is_recorded_or_refused.py
============================================================

The acknowledge control shipped approved-but-unexecuted: the environment that
built it had no interpreter, so the routes were verified by reading and by AST
only. This file is the execution, and it holds the contract the control was
approved on:

    an acknowledgement is either **written durably and attributed**, or the
    request is **refused with a reason** — it is never reported as done when it
    was not.

The four ways that contract can be broken, each with a control that would fail
if the guard were removed:

1. **A write that did not land reads as success.** The store raises on commit;
   the route must answer 503 `incident_not_acknowledged`, and the response must
   not contain an acknowledgement field at all.
2. **The substitute client is treated as the store.** `get_sync_redis_client()`
   returns an in-process fakeredis when nothing answers. An acknowledgement
   written there looks identical to a real one until the process restarts and
   the record is gone — so the write path refuses it, exactly as the read path
   already refuses it (F-50).
3. **The second operator overwrites the first.** An acknowledgement is one
   person's statement that they have seen something. The first one stands, the
   second caller is *told* who saw it, and nothing is written on that call.
4. **A concurrent fire is erased.** The history lives under one key, so a naive
   read-modify-write drops any alert that fired in between — a control that
   silently deletes incidents. The optimistic transaction (WATCH/MULTI) must
   re-read and retry; the test performs a real interfering write and asserts the
   interfering incident survives *and* the acknowledgement lands.

`_log_superadmin_action` writes to the audit-log table and falls back to the
logger on any database error; the stub user below answers any attribute with an
empty string so the *audit* path cannot fail this suite for reasons unrelated to
the behaviour under test. Nothing else is stubbed: the routes, the payload
builder, and the write path are the real ones, against a store this file owns
(and which is not a fakeredis, so it is treated as a live one).
"""

from __future__ import annotations

import asyncio
import json
import types

import pytest
from fastapi import HTTPException

from api.superadmin import alerting
from cache.redis_client import _get_or_create_fakeredis


# ── the store ───────────────────────────────────────────────────────────────


class _Pipe:
    """The slice of a redis pipeline the write path uses."""

    def __init__(self, store: _Store) -> None:
        self.store = store
        self.queued: list[tuple[str, tuple, dict]] = []
        self.watching = False

    def __enter__(self) -> _Pipe:
        return self

    def __exit__(self, *exc) -> bool:
        return False

    def watch(self, key: str) -> None:
        self.watching = True
        self.store.watch_calls += 1

    def unwatch(self) -> None:
        self.watching = False

    def get(self, key: str) -> str | None:
        return self.store.data.get(key)

    def multi(self) -> None:
        return None

    def set(self, key: str, value: str, ex: int | None = None, **kw) -> None:
        self.queued.append((key, (value,), {"ex": ex}))

    def execute(self) -> list:
        # The interfering write: something fires between our read and our commit.
        if self.store.interfere_once:
            self.store.interfere_once = False
            history = json.loads(self.store.data.get(self.store.key) or "[]")
            history.append(
                {
                    "event_id": "concurrent-fire-0001",
                    "rule_id": "ar_error_rate",
                    "rule_name": "API Error Rate > 5%",
                    "severity": "warning",
                    "detail": "fired while the acknowledgement was in flight",
                    "fired_at": "2026-10-13T05:59:59+00:00",
                }
            )
            self.store.data[self.store.key] = json.dumps(history)
            try:
                from redis.exceptions import WatchError
            except Exception:  # pragma: no cover
                raise RuntimeError("redis is a hard dependency of this path")
            raise WatchError("the history key changed under the transaction")

        if self.store.fail_on_commit:
            raise RuntimeError("simulated store failure on commit")
        for key, args, kw in self.queued:
            self.store.set(key, *args, **kw)
        self.queued.clear()
        return [True for _ in self.queued]


class _Store:
    """A live-looking store: `get`/`set` and a pipeline with WATCH semantics.

    Deliberately *not* a fakeredis instance — `is_redis_substitute()` detects the
    substitute structurally, and if this class looked like one, every test here
    would be testing the refusal path instead of the happy one.
    """

    def __init__(self, entries: list[dict] | None = None) -> None:
        self.key = alerting._HISTORY_KEY
        self.data: dict[str, str] = {}
        self.writes: list[str] = []
        self.watch_calls = 0
        self.fail_on_commit = False
        self.interfere_once = False
        if entries is not None:
            self.data[self.key] = json.dumps(entries)

    def get(self, key: str) -> str | None:
        return self.data.get(key)

    def set(self, key: str, value: str, ex: int | None = None, **kw) -> bool:
        if self.fail_on_commit:
            raise RuntimeError("simulated store failure on set")
        self.data[key] = value
        self.writes.append(value)
        return True

    def pipeline(self, *a, **kw) -> _Pipe:
        return _Pipe(self)

    def entries(self) -> list[dict]:
        return json.loads(self.data.get(self.key) or "[]")


class _AnyAttr(types.SimpleNamespace):
    """The audit-log stub: any attribute the helper asks for is an empty string.

    Scoped to `_log_superadmin_action`'s reading of the acting user; the incident
    record and the write path never see this object.
    """

    def __getattr__(self, name: str) -> str:
        return ""


USER = _AnyAttr(email="ops@hopefx.io", sub="ops-1", id="ops-1", role="superadmin")

INCIDENT = {
    "event_id": "1b88f6c5-0000-4000-8000-000000000001",
    "rule_id": "ar_drawdown_10",
    "rule_name": "Portfolio Drawdown > 10%",
    "severity": "critical",
    "detail": "measured drawdown 11.2% against a 10% threshold",
    "fired_at": "2026-10-13T04:23:58+00:00",
}


@pytest.fixture()
def store(monkeypatch) -> _Store:
    """A store that counts as live, wired in where the route looks for one."""
    from cache import redis_client

    s = _Store([dict(INCIDENT)])
    monkeypatch.setattr(redis_client, "get_sync_redis_client", lambda: s)
    monkeypatch.delenv("REDIS_URL", raising=False)
    return s


def ack(event_id: str = INCIDENT["event_id"], user: _AnyAttr = USER) -> dict:
    return asyncio.run(alerting.acknowledge_fired_incident(event_id, severity=None, rule_id=None, limit=100, user=user))


def unack(event_id: str = INCIDENT["event_id"], user: _AnyAttr = USER) -> dict:
    return asyncio.run(
        alerting.unacknowledge_fired_incident(event_id, severity=None, rule_id=None, limit=100, user=user)
    )


def refusal(fn, *a, **kw) -> HTTPException:
    with pytest.raises(HTTPException) as caught:
        fn(*a, **kw)
    return caught.value


# ── the happy path, and the attribution it must carry ───────────────────────


class TestAnAcknowledgementIsWrittenAndAttributed:
    def test_the_operator_is_recorded_and_the_incident_comes_back(self, store):
        payload = ack()
        assert payload["acknowledgement"]["changed"] is True
        assert payload["acknowledgement"]["acknowledged_by"] == "ops@hopefx.io"
        assert payload["incident"]["acknowledged_by"] == "ops@hopefx.io"
        assert payload["incident"]["acknowledged_at"]
        assert store.writes, "nothing was written to the store"

    def test_the_acknowledged_field_leaves_the_unstated_list(self, store):
        before = alerting._incident_payload(dict(INCIDENT), [], {})
        assert "acknowledged_by" in before["unstated"]
        after = ack()
        assert "acknowledged_by" not in after["unstated"], (
            "the page would still tell the operator nobody had acknowledged it"
        )

    def test_acknowledging_is_not_resolving(self, store):
        after = ack()
        assert "resolved_at" in after["unstated"], (
            "an acknowledgement is one person saying they saw it; it must not read as a resolution"
        )
        assert after["incident"].get("resolved_at") in (None, "")

    def test_a_derived_id_becomes_a_stored_one(self, store):
        """An entry with no event_id gets the resolved id written down, so the
        acknowledgement is attached to a durable key rather than to a hash of
        fields it may then change."""
        entry = {k: v for k, v in INCIDENT.items() if k != "event_id"}
        store.data[store.key] = json.dumps([entry])
        resolved = alerting._incident_id(entry)
        payload = ack(resolved)
        assert payload["incident"]["event_id"] == resolved
        assert payload["id_origin"] == "stored"
        assert store.entries()[0]["acknowledged_by"] == "ops@hopefx.io"


# ── the first acknowledgement stands ────────────────────────────────────────


class TestTheFirstAcknowledgementStands:
    def test_a_second_operator_is_told_who_saw_it_first(self, store):
        ack()
        writes_after_first = len(store.writes)
        other = _AnyAttr(email="second@hopefx.io", sub="ops-2", id="ops-2", role="superadmin")
        payload = ack(user=other)
        assert payload["acknowledgement"]["already_acknowledged"] is True
        assert payload["acknowledgement"]["changed"] is False
        assert payload["incident"]["acknowledged_by"] == "ops@hopefx.io", (
            "the second caller's name overwrote the record of who actually saw it"
        )
        assert len(store.writes) == writes_after_first, "the no-op path wrote to the store"

    def test_withdrawing_clears_it_and_returns_it_to_unstated(self, store):
        ack()
        payload = unack()
        assert payload["incident"]["acknowledged_by"] in (None, "")
        assert "acknowledged_by" in payload["unstated"]
        assert store.entries()[0]["acknowledged_by"] in (None, "")


# ── the four refusals ───────────────────────────────────────────────────────


class TestAWriteThatDidNotLandIsNeverReportedAsDone:
    def test_a_store_failure_on_commit_refuses_with_a_reason(self, store):
        store.fail_on_commit = True
        exc = refusal(ack)
        assert exc.status_code == 503
        assert exc.detail["error"] == "incident_not_acknowledged"
        assert exc.detail["reason"] == "history_write_failed"
        assert "still unacknowledged" in exc.detail["note"]

    def test_the_refused_response_carries_no_acknowledgement(self, store):
        store.fail_on_commit = True
        exc = refusal(ack)

        # On the *shape*, not on the word. The first version of this assertion
        # searched the serialised body for "acknowledgement" and failed against a
        # note that says the acknowledgement was **not** written — the note names
        # the thing precisely because it did not happen, which is the honesty the
        # route is supposed to have. What must be absent is any field a caller
        # could read as done; the success payload has no business in a refusal.
        def key_names(node, found=None):
            found = set() if found is None else found
            if isinstance(node, dict):
                for k, v in node.items():
                    found.add(k)
                    key_names(v, found)
            elif isinstance(node, (list, tuple)):
                for v in node:
                    key_names(v, found)
            return found

        keys = key_names(exc.detail)
        assert "acknowledgement" not in keys
        assert "acknowledged_by" not in keys
        assert store.entries()[0].get("acknowledged_by") is None

    def test_an_unreadable_store_refuses_before_writing_anything(self, monkeypatch):
        from cache import redis_client

        monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6399/0")
        monkeypatch.setattr(redis_client, "get_sync_redis_client", lambda: None)
        exc = refusal(ack)
        assert exc.status_code == 503
        assert exc.detail["error"] == "alert_history_unavailable"
        assert exc.detail["reason"] == "redis_unreachable"
        assert "nothing was acknowledged" in exc.detail["note"]

    def test_the_substitute_client_is_refused_for_a_write(self, monkeypatch):
        """The in-process stand-in answers every command, so without this refusal
        the acknowledgement would be reported as recorded and would die with the
        process."""
        from cache import redis_client

        substitute = _get_or_create_fakeredis()
        monkeypatch.setattr(redis_client, "get_sync_redis_client", lambda: substitute)
        monkeypatch.delenv("REDIS_URL", raising=False)
        exc = refusal(ack)
        assert exc.status_code == 503
        assert exc.detail["reason"] == "redis_substitute_not_connected"
        # The substitute must not have been written through: the point of the
        # refusal is that using it would look like success.
        assert substitute.get(alerting._HISTORY_KEY) in (None, b"", "")

    def test_an_unknown_incident_is_a_404_even_with_a_live_store(self, store):
        exc = refusal(ack, "00000000-0000-4000-8000-00000000dead")
        assert exc.status_code == 404
        assert exc.detail["error"] == "unknown_incident"
        assert store.writes == [], "a 404 for an unknown incident wrote to the store"


# ── the concurrent fire ─────────────────────────────────────────────────────


class TestAConcurrentFireIsNotErased:
    def test_an_interfering_write_forces_a_reread_and_the_incident_survives(self, store):
        store.interfere_once = True
        payload = ack()
        assert payload["acknowledgement"]["changed"] is True
        assert store.watch_calls >= 2, (
            "the transaction committed on the first attempt, so it never re-read — "
            "the interfering write would have been erased"
        )
        entries = store.entries()
        ids = [e.get("event_id") for e in entries]
        assert "concurrent-fire-0001" in ids, "the alert that fired mid-transaction was erased"
        acked = [e for e in entries if e.get("event_id") == INCIDENT["event_id"]][0]
        assert acked["acknowledged_by"] == "ops@hopefx.io"
        assert len(entries) == 2, f"expected both incidents, got {len(entries)}"

    def test_the_write_is_a_single_transaction_not_a_blind_overwrite(self, store):
        """Control for the test above: with no interference the commit still goes
        through the transaction (watch → multi → execute), so the retry path is
        not the only path that exists."""
        ack()
        assert store.watch_calls == 1
        assert len(store.writes) == 1
