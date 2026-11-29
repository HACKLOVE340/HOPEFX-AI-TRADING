"""Money/security records must not report success on a write that never landed.

Finding `CONFIG-STORE-WRITE-RESULT-DISCARDED`. `api/db_store.py::db_set` catches every
exception and reports failure by returning `False`, so a route that ignores that return
value answers `{"success": true}` about a subscription, a KYC submission, or a copy
allocation that was never recorded. Six routes now go through
`api/db_store.db_set_or_refuse`; each one gets a refusal test and a success test here,
because a route that refused *always* would pass a refusal-only suite.

Two things this file deliberately does not pretend to cover, said out loud rather than
left implicit:

* The three `api/two_factor.py` helpers keep their in-memory fallback (see
  `test_api_two_factor_memory_fallback_keeps_secret_encrypted`), so a 503 there would
  remove the deployment mode that file exists to support. That is an owner decision, and
  the register finding records it as unresolved instead of counting it closed.
* `copy_trader` (mounted at `/api/social/copy/{trader_id}`) is asserted at the helper and the source, not over
  HTTP: its dependency is `require_plan("professional")`, which needs a live subscription
  record, and stubbing that would test the stub.
"""

from __future__ import annotations

import ast
import copy
from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from api import db_store
from api.db_store import db_set_or_refuse
from api.auth import get_current_user

USER = "acct-write-discipline"


class Store:
    """A stand-in for the record store that can be told to fail.

    Both directions copy, because `db_get` JSON-decodes: a fake that hands out the live
    object lets a handler that never wrote still appear to have written, which is exactly
    the confusion this file is about.
    """

    def __init__(self, data: dict | None = None) -> None:
        self.data = data or {}
        self.writes: list[str] = []
        self.ok = True

    def get(self, key):
        value = self.data.get(key)
        return None if value is None else copy.deepcopy(value)

    def set(self, key, value, **_kw):
        self.writes.append(key)
        if not self.ok:
            return False
        self.data[key] = copy.deepcopy(value)
        return True


@pytest.fixture
def store(monkeypatch):
    box = Store()
    # Patched on `api.db_store`, not on the route modules: the handlers import `db_get`
    # inside their bodies, so a module-level patch of `api.billing.db_set` would be
    # shadowed by that import and the real store would answer instead.
    monkeypatch.setattr(db_store, "db_get", box.get)
    monkeypatch.setattr(db_store, "db_set", box.set)
    return box


@pytest.fixture
def client(store):
    from api import billing
    from api.kyc import kyc_alias_router

    app = FastAPI()
    app.include_router(billing.router)
    app.include_router(kyc_alias_router)

    class _User:
        sub = USER
        email = "trader@example.com"
        role = "trader"
        is_active = True
        plan = "pro"

    app.dependency_overrides[get_current_user] = lambda: _User()
    # `raise_server_exceptions=False` so a bug inside the route arrives as a 500 to be
    # asserted on, instead of a re-raised exception that looks like a broken harness.
    return TestClient(app, raise_server_exceptions=False)


# ── the helper itself ─────────────────────────────────────────────────────────
def test_the_helper_refuses_only_a_measured_failure(monkeypatch):
    """`True` passes silently, `False` raises 503.

    The asymmetric pair matters: if the helper raised on a truthy return too, every route
    below would "pass" for the wrong reason.
    """
    calls = []
    monkeypatch.setattr(db_store, "db_set", lambda *a, **k: calls.append(a) or True)
    db_set_or_refuse("subscription:x", {"plan": "pro"}, what="The plan change")
    assert calls == [("subscription:x", {"plan": "pro"})]

    monkeypatch.setattr(db_store, "db_set", lambda *a, **k: False)
    with pytest.raises(HTTPException) as exc:
        db_set_or_refuse("subscription:x", {"plan": "pro"}, what="The plan change")
    assert exc.value.status_code == 503
    # Wording: "could not be recorded", not "nothing happened" — some callers have
    # already touched a file or an address before asking the store.
    assert "could not be recorded" in exc.value.detail
    assert "not in effect" in exc.value.detail


def test_the_helper_does_not_swallow_the_stores_own_exception(monkeypatch):
    """A raising store must still raise: the helper guards a return value, not a crash."""

    def _boom(*_a, **_k):
        raise RuntimeError("connection pool exhausted")

    monkeypatch.setattr(db_store, "db_set", _boom)
    with pytest.raises(RuntimeError):
        db_set_or_refuse("kyc:x", {}, what="Your KYC submission")


# ── the three subscription routes ────────────────────────────────────────────
SUB_KEY = f"subscription:{USER}"


@pytest.mark.parametrize(
    ("path", "payload", "field"),
    [
        ("/api/billing/subscription/cancel", None, "cancel_at_period_end"),
        ("/api/billing/subscription/resume", None, "cancel_at_period_end"),
        ("/api/billing/subscription/change", {"plan": "elite"}, "plan"),
    ],
    ids=["cancel", "resume", "change-plan"],
)
def test_a_recorded_write_reports_success_and_is_readable(client, store, path, payload, field):
    """The positive control, for each route: the field the reply claims is the field stored."""
    store.data[SUB_KEY] = {"plan": "starter", "cancel_at_period_end": False}

    res = client.post(path, json=payload) if payload else client.post(path)

    assert res.status_code == 200, res.text
    assert res.json()["success"] is True
    expected = {"cancel": True, "resume": False, "change": "elite"}[path.rsplit("/", 1)[-1]]
    assert store.data[SUB_KEY][field] == expected
    assert SUB_KEY in store.writes


@pytest.mark.parametrize(
    ("path", "payload", "message"),
    [
        ("/api/billing/subscription/cancel", None, "cancellation request"),
        ("/api/billing/subscription/resume", None, "resumption"),
        ("/api/billing/subscription/change", {"plan": "elite"}, "plan change"),
    ],
    ids=["cancel", "resume", "change-plan"],
)
def test_an_unrecorded_write_refuses_instead_of_reporting_success(client, store, path, payload, message):
    """The refusal, for each route, with the record left exactly as it was."""
    before = {"plan": "starter", "cancel_at_period_end": False}
    store.data[SUB_KEY] = copy.deepcopy(before)
    store.ok = False

    res = client.post(path, json=payload) if payload else client.post(path)

    assert res.status_code == 503, f"{path} answered {res.status_code}: {res.text[:200]}"
    assert message in res.json()["detail"], res.json()
    assert store.data[SUB_KEY] == before, "a refused write must not half-apply"


def test_the_store_was_still_asked_for_the_subscription_write(client, store):
    """Anti-vacuity: a 503 from an early bail-out would leave `writes` empty.

    Every refusal test above passes if someone deletes the write and raises first; this
    one does not, so the pair has to be read together.
    """
    store.data[SUB_KEY] = {"plan": "starter"}
    store.ok = False

    res = client.post("/api/billing/subscription/change", json={"plan": "elite"})

    assert res.status_code == 503
    assert store.writes == [SUB_KEY]


def test_change_plan_reports_the_old_plan_from_the_record(client, store):
    """The `old_plan` field used to be the literal `"unknown"` on the failure path.

    It is a number in an invoice, so it is asserted on the success path: `"starter"` must
    come from the stored record, and the refused path no longer exists to answer at all.
    """
    store.data[SUB_KEY] = {"plan": "starter"}

    res = client.post("/api/billing/subscription/change", json={"plan": "elite"})

    assert res.status_code == 200
    assert res.json() == {"success": True, "old_plan": "starter", "new_plan": "elite"}


# ── the two KYC routes ───────────────────────────────────────────────────────
KYC_KEY = f"kyc:{USER}"


def test_kyc_submit_reports_success_when_the_record_lands(client, store):
    store.data[KYC_KEY] = {"documents": [{"type": "PASSPORT"}, {"type": "PROOF_OF_ADDRESS"}]}

    res = client.post("/api/kyc/submit")

    assert res.status_code == 200, res.text
    assert store.data[KYC_KEY]["status"] == "pending"
    assert KYC_KEY in store.writes


def test_kyc_submit_refuses_a_write_the_store_rejected(client, store):
    """`test_a_failed_write_does_not_report_success` covers a *raising* store.

    This is the other half, and the one the comment in the handler used to promise:
    `db_set` returning `False` is the failure that actually happens when the database is
    merely unhappy, and it never reaches an `except` clause.
    """
    store.data[KYC_KEY] = {"documents": [{"type": "PASSPORT"}, {"type": "PROOF_OF_ADDRESS"}]}
    store.ok = False

    res = client.post("/api/kyc/submit")

    assert res.status_code == 503, res.text
    assert "KYC submission" in res.json()["detail"]
    assert store.data[KYC_KEY].get("status") != "pending", "a refused submission was queued anyway"
    assert store.writes == [KYC_KEY]


def test_kyc_document_upload_refuses_when_the_metadata_cannot_be_stored(client, store):
    """The file is on disk and the record says nothing: the one state a retry cannot fix.

    No file is sent at all, which keeps the test off `data/kyc_uploads/`; the handler
    appends its metadata and reaches the write either way, and that write is the subject.
    """
    store.data[KYC_KEY] = {"status": "pending", "documents": []}
    store.ok = False

    res = client.post("/api/kyc/documents", params={"doc_type": "passport"})

    assert res.status_code == 503, res.text
    assert "document record" in res.json()["detail"]
    assert store.data[KYC_KEY]["documents"] == [], "the doc list was mutated in the store anyway"
    assert store.writes == [KYC_KEY]


def test_kyc_document_upload_reports_success_and_appends_when_the_record_lands(client, store):
    store.data[KYC_KEY] = {"status": "pending", "documents": []}

    res = client.post("/api/kyc/documents", params={"doc_type": "passport"})

    assert res.status_code == 200, res.text
    assert len(store.data[KYC_KEY]["documents"]) == 1
    assert store.data[KYC_KEY]["documents"][0]["type"] == "passport"


# ── the copy subscription: helper + wiring, not HTTP ─────────────────────────
_FEED = Path(__file__).resolve().parents[2] / "api" / "social_feed.py"


def _func_source(tree: ast.AST, name: str) -> str:
    for node in ast.walk(tree):
        if isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)) and node.name == name:
            return ast.unparse(node)
    raise AssertionError(f"{name} not found in social_feed.py — it was renamed, not fixed")


def test_the_copy_subscription_handler_asks_the_store_or_refuses():
    """The subscription write goes through the refusing helper, not the bare one.

    Read off the syntax tree rather than a regex: `db_set(` is a prefix of
    `db_set_or_refuse(`, so a text match would pass on either.
    """
    src = _func_source(ast.parse(_FEED.read_text()), "copy_trader")

    assert "db_set_or_refuse(" in src, "the copy subscription write is unchecked again"
    assert not any(
        isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "db_set"
        for n in ast.walk(ast.parse(src))
    ), "a bare db_set in this handler discards the store's answer"


def test_the_copy_subscription_handler_cannot_swallow_its_own_refusal():
    """The `except HTTPException: raise` arm has to be on the persist `try`, ahead of the broad one.

    `HTTPException` is an `Exception`, so a broad handler placed first would log the
    refusal and then return "Now copying trader X" — the defect this finding is about,
    wearing a try/except. The check is attached to the `try` node that actually contains
    the persist call, because `copy_trader` has other guarded blocks and an ordering test
    over the whole function would pass or fail on unrelated handlers.
    """
    tree = ast.parse(_func_source(ast.parse(_FEED.read_text()), "copy_trader"))
    persist = next(
        (
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Try)
            and any(
                isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == "db_set_or_refuse"
                for c in ast.walk(node)
            )
        ),
        None,
    )
    assert persist is not None, "copy_trader no longer writes through db_set_or_refuse at all"
    assert len(persist.handlers) == 2, f"expected (rethrow, broad), got {len(persist.handlers)} handlers"

    rethrow, broad = persist.handlers
    caught = [n.id for n in ast.walk(rethrow.type) if isinstance(n, ast.Name)]
    assert caught == ["HTTPException"], caught
    assert all(isinstance(s, ast.Raise) for s in rethrow.body), "the HTTPException arm must re-raise"
    broad_names = [n.id for n in ast.walk(broad.type) if isinstance(n, ast.Name)]
    assert "Exception" in broad_names, broad_names
