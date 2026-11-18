"""Sub-account transfers must not report a movement the store refused.

`POST /api/accounts/sub-accounts/{account_id}/transfer` is a P0 money route that had no
test of its own, and its two writes went through `api/accounts.py::_store_set`, which was
typed `-> None` and discarded `db_set`'s verdict. That second fact is why the finding
`CONFIG-STORE-WRITE-RESULT-DISCARDED` could read "3 sites left" while this route was still
answering 200 for money that never moved: the probe matches a literal money-shaped key on
the `db_set(` line, and here the key is a variable one frame up.

A transfer is two writes with no transaction between them, so the interesting failure is
"exactly one landed". The route debits first, credits second, and rolls the debit back if
the credit refuses — never creating balance out of a failure. These tests pin all four
outcomes, each with the store read back afterwards, because the reply body is not evidence.
"""

from __future__ import annotations

import copy
import os
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("SECURITY_JWT_SECRET", "unit-test-accounts-secret-32chars!!")

from api.accounts import _account_key, _store_set
from api.accounts import router as accounts_router
from api.auth import TokenPayload, get_current_user

pytestmark = pytest.mark.integration

OWNER = "acct-durability-user"
OTHER = "someone-else"
SRC = "sub-src"
DST = "sub-dst"


def _account(account_id: str, balance: str) -> dict[str, Any]:
    return {"account_id": account_id, "label": account_id, "broker": "oanda_paper", "balance": balance}


class Store:
    """A key-value store that can refuse selectively, and remembers being asked.

    `refuse_for` matches substrings of the key, which is what makes "the credit failed but
    the debit landed" reachable: the two writes are different keys of the same account
    family, and any other way of forcing that interleaving means editing the route.
    """

    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data
        self.writes: list[str] = []
        self.refuse_for: tuple[str, ...] = ()
        self.raise_on_write = False

    def get(self, key: str):
        value = self.data.get(key)
        return None if value is None else copy.deepcopy(value)

    def set(self, key: str, value, **_kw):
        self.writes.append(key)
        if any(part in key for part in self.refuse_for):
            return False
        self.data[key] = copy.deepcopy(value)
        return True

    def delete(self, key: str):
        self.data.pop(key, None)
        return True


@pytest.fixture
def store() -> Store:
    return Store(
        {
            _account_key(OWNER, SRC): _account(SRC, "1000.00"),
            _account_key(OWNER, DST): _account(DST, "250.00"),
            _account_key(OTHER, "victim"): _account("victim", "9999.00"),
        }
    )


@pytest.fixture
def client(store: Store, monkeypatch) -> TestClient:
    """Mount the accounts router over the fake store, with the SQL branch closed off.

    `api/accounts.py` imports `db_get`/`db_set` inside its helpers, so the patches go on
    `api.db_store` — that is where the calls resolve, and patching the router module would
    leave the real store answering behind the fake's back.
    """
    app = FastAPI()
    app.include_router(accounts_router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub=OWNER, role="admin")

    from api import db_store

    monkeypatch.setattr(db_store, "db_get", store.get)
    monkeypatch.setattr(db_store, "db_set", store.set)
    monkeypatch.setattr(db_store, "db_delete", store.delete)

    # Force the key-value path: the module prefers a SQL table when a session exists, and a
    # test that quietly exercised the SQL branch would be testing nothing here.
    from api import accounts

    for name in (
        "_db_session",
        "_db_list_sub_accounts",
        "_db_create_sub_account",
        "_db_update_sub_account",
        "_db_get_account",
    ):
        if hasattr(accounts, name):
            monkeypatch.setattr(accounts, name, lambda *_a, **_k: None)

    return TestClient(app, raise_server_exceptions=False)


#: The decorator path in `api/accounts.py`, whole, so this file is evidence for
#: `POST /sub-accounts/{account_id}/transfer` and not merely for `_save_account` — the
#: difference between "a test touches this code" and "a test exercises this endpoint".
TRANSFER = "/sub-accounts/{account_id}/transfer"


def _transfer(c: TestClient, amount: float, to: str = DST, frm: str = SRC):
    return c.post(
        "/api/accounts" + TRANSFER.format(account_id=frm),
        json={"to_account_id": to, "amount": amount},
    )


def _balances(store: Store) -> tuple[float, float]:
    # `float()`, not a string compare: the route re-quantises and the record holds a number,
    # so matching on "600.00" would assert a storage format nobody promised.
    return (
        float(store.data[_account_key(OWNER, SRC)]["balance"]),
        float(store.data[_account_key(OWNER, DST)]["balance"]),
    )


# ── the wrapper the probe cannot see ─────────────────────────────────────────
def test_the_wrapper_reports_the_verdict_it_used_to_swallow(store, client):
    """`_store_set` returns a bool now; `-> None` was the hole, not the call sites."""
    assert _store_set("sub_account:x:y", {"balance": "1.00"}) is True
    store.refuse_for = ("sub_account:x:y",)
    assert _store_set("sub_account:x:y", {"balance": "2.00"}) is False


# ── the success path, which the refusal tests would otherwise be unable to prove ─
def test_a_recorded_transfer_moves_the_same_amount_to_both_sides(client, store):
    res = _transfer(client, 400.0)

    assert res.status_code == 200, res.text
    assert _balances(store) == (600.00, 650.00)
    # Conservation, read from the store rather than the reply: 400 left one record and
    # entered the other, and that is the whole promise of the route.
    assert float(_balances(store)[0]) + float(_balances(store)[1]) == 1250.00


# ── the refusals ─────────────────────────────────────────────────────────────
def test_a_refused_debit_does_not_report_a_transfer(client, store):
    store.refuse_for = ("sub_account:",)

    res = _transfer(client, 400.0)

    assert res.status_code == 503, res.text
    assert "not in effect" in res.json()["detail"], res.json()
    assert _balances(store) == (1000.00, 250.00), "the store still says 1000/250, so the reply lied"


def test_the_route_asked_the_store_before_refusing(client, store):
    """Anti-vacuity: a 503 from a bail-out before the write would leave `writes` empty.

    Read together with the refusal tests, this is what stops "refuse unconditionally" from
    passing the suite — the pair the crypto-order cancel work established.
    """
    store.refuse_for = ("sub_account:",)

    assert _transfer(client, 400.0).status_code == 503
    assert store.writes == [_account_key(OWNER, SRC)], "the credit was attempted before the debit"


def test_a_refused_credit_rolls_the_debit_back(client, store):
    """The one interleaving that matters: the source write landed, the destination refused.

    Without a rollback the account loses 400 and nobody sent it anywhere. The test asserts
    the *stored* balance is back to 1000, and that the message says so rather than claiming
    the money is safe on faith.
    """
    store.refuse_for = (_account_key(OWNER, DST),)

    res = _transfer(client, 400.0)

    assert res.status_code == 503, res.text
    assert "put back" in res.json()["detail"], res.json()
    assert _balances(store)[0] == 1000.00
    assert _balances(store)[1] == 250.00
    # Debit, then the refused credit attempt, then the rollback of the debit. The refused
    # write is still in the list because the store records being asked — that is what makes
    # this an assertion about the order of operations and not just about the outcome.
    assert store.writes == [
        _account_key(OWNER, SRC),
        _account_key(OWNER, DST),
        _account_key(OWNER, SRC),
    ]


def test_a_failed_rollback_says_the_balance_may_be_wrong(client, store, caplog, monkeypatch):
    """When even the undo is refused, the reply must not imply the state is clean.

    "No balance changed" here would be a second, worse lie: the deduction really is stored.
    The ERROR log is what an operator pages on, so it is asserted too.
    """
    mode = {"first": True}
    real_set = store.set

    def _flaky(key, value, **kw):
        # Let the debit land, refuse the credit, then refuse the rollback as well.
        if _account_key(OWNER, DST) in key or (key == _account_key(OWNER, SRC) and not mode["first"]):
            mode["first"] = False
            return False
        return real_set(key, value, **kw)

    from api import db_store

    monkeypatch.setattr(db_store, "db_set", _flaky)

    with caplog.at_level("ERROR"):
        res = _transfer(client, 400.0)

    assert res.status_code == 503, res.text
    assert "could not be put back" in res.json()["detail"], res.json()
    assert "could not be rolled back" in caplog.text
    assert _balances(store)[0] == 600.00, "the rollback undid what was never done"


# ── ownership, which the 503 work must not have disturbed ────────────────────
def test_a_transfer_into_another_users_account_is_a_404_not_a_403(client, store):
    """404, because confirming the id exists is itself a leak.

    Kept in this file deliberately: the refusal path reads and writes the same records, so
    it is where an ownership regression would surface as a 503 instead of a 404.
    """
    res = _transfer(client, 1.0, to="victim")

    assert res.status_code == 404, res.text
    assert "Destination sub-account not found" in res.json()["detail"]
    assert store.writes == [], "an unowned account still reached the store"
