"""`api/nucleus.py`: every route is superadmin-only, scoped to the caller, and validates
its body; the approval store reports a write it could not make and retires a token so it
authorises one execution, for the operator it was issued to.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import nucleus
from api.auth import TokenPayload


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(nucleus.router)
    app.dependency_overrides[nucleus._superadmin] = lambda: TokenPayload(sub="root", role="superadmin")
    return TestClient(app)


def _p(path: str) -> str:
    prefix = nucleus.router.prefix or ""
    return f"{prefix}{path}"


def test_the_routes_refuse_an_anonymous_caller():
    app = FastAPI()
    app.include_router(nucleus.router)
    r = TestClient(app).get(_p("/classify"), params={"request": "hello"})
    assert r.status_code in (401, 403)


def test_classify_and_agents_answer_for_a_request(client):
    r = client.get(_p("/classify"), params={"request": "what is the gold price"})
    assert r.status_code == 200
    assert r.json()["complexity"] in ("simple", "complex", "deep")
    r = client.get(_p("/agents"), params={"request": "analyse risk and execution"})
    assert r.status_code == 200
    assert r.json()["count"] == len(r.json()["agents"])


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/plan", {}),
        ("/execute", {}),
        ("/workspace/deposit", {"agent_id": "a"}),
        ("/authority/approval", {}),
        ("/instances/spawn", {}),
        ("/instances/scale-down", {}),
        ("/orchestration/pipeline", {}),
    ],
)
def test_a_missing_required_field_is_a_400(client, path, body):
    assert client.post(_p(path), json=body).status_code == 400


def test_plan_returns_a_plan_without_executing(client):
    r = client.post(_p("/plan"), json={"request": "summarise the day"})
    assert r.status_code == 200
    assert isinstance(r.json(), dict)


def test_workspace_deposit_is_bound_to_the_caller_and_scoped_in_stats(client):
    r = client.post(
        _p("/workspace/deposit"),
        json={"agent_id": "a1", "task_id": "t1", "finding": "gold up", "operator_id": "mallory", "division": "res"},
    )
    assert r.status_code == 200
    # `WorkspaceEntry.to_dict()` carries provenance under "evidence"; the operator is
    # the token's subject there, never the body's "mallory".
    assert r.json()["evidence"]["operator_id"] == "root", "operator comes from the token, never the body"
    stats = client.get(_p("/workspace/stats")).json()
    assert stats["operator_id"] == "root"
    assert stats["total_entries"] >= 1
    listed = client.get(_p("/workspace"), params={"task_id": "t1"}).json()
    assert listed["count"] >= 1


def test_verifying_an_unknown_entry_is_a_404(client):
    assert client.post(_p("/workspace/verify/no-such-entry"), json={}).status_code == 404


def test_verification_runs_the_evidence_verifier_over_the_callers_entries(client):
    """`GET /verification` answered 500 on every call: it called `EvidenceVerifier.verify`,
    a method that class has never had (it has `verify_all`)."""
    client.post(
        _p("/workspace/deposit"),
        json={"agent_id": "a1", "task_id": "tv", "finding": "gold up on the session", "division": "res"},
    )
    r = client.get(_p("/verification"), params={"task_id": "tv"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total_checked"] >= 1
    assert body["overall_status"] in ("passed", "warning", "unresolved", "failed")


def _deposit(client, finding: str, confidence: float, task_id: str) -> str:
    r = client.post(
        _p("/workspace/deposit"),
        json={"agent_id": "a1", "task_id": task_id, "finding": finding, "confidence": confidence},
    )
    assert r.status_code == 200, r.text
    return r.json()["entry_id"]


def test_marking_an_entry_verified_runs_the_verifier_and_can_succeed(client):
    """`POST /workspace/verify/{id}` with an existing entry answered 500: it called
    `EvidenceVerifier.check_entry`, which does not exist (the method is `verify_entry`).
    Only the 404 path ever ran, so no entry could be marked verified at all."""
    entry_id = _deposit(
        client,
        "Gold rose 1.2% to 2400 per data/cache/xauusd.csv, confirmed by two sources over the session",
        0.6,
        "tm1",
    )
    client.app.dependency_overrides[nucleus._superadmin] = lambda: TokenPayload(sub="reviewer", role="superadmin")
    r = client.post(_p(f"/workspace/verify/{entry_id}"), json={})
    assert r.status_code == 200, r.text
    assert r.json() == {"entry_id": entry_id, "verified": True, "checker_status": "warning", "reviewer": "reviewer"}


def test_an_entry_the_verifier_cannot_resolve_is_refused_not_marked(client):
    """The author is not an independent reviewer: refused, never marked verified."""
    entry_id = _deposit(client, "gold up", 0.5, "tm2")
    r = client.post(_p(f"/workspace/verify/{entry_id}"), json={})
    assert r.status_code == 403, r.text
    assert "independent review" in r.json()["detail"]
    listed = client.get(_p("/workspace"), params={"task_id": "tm2"}).json()
    assert all(not e["verified"] for e in listed["entries"])


def test_unmarking_skips_the_verifier(client):
    entry_id = _deposit(client, "gold up", 0.5, "tm3")
    r = client.post(_p(f"/workspace/verify/{entry_id}"), json={"verified": False})
    assert r.status_code == 200, r.text
    assert r.json()["checker_status"] == "skipped"


def test_authority_ladder_answers(client):
    ladder = client.get(_p("/authority")).json()
    assert ladder["operator_id"] == "root"
    assert ladder["require_2fa"] is True


def test_an_unknown_authority_level_is_refused(client):
    r = client.post(_p("/authority/approval"), json={"action": "x", "level": "godmode"})
    assert r.status_code == 400


def test_instances_lifecycle_and_limits(client):
    assert client.post(_p("/instances/spawn"), json={"role_id": "r", "count": 51}).status_code == 400
    one = client.post(_p("/instances/spawn"), json={"role_id": "r"})
    assert one.status_code == 200
    many = client.post(_p("/instances/spawn"), json={"role_id": "r", "count": 2})
    assert many.status_code == 200 and many.json()["count"] == 2
    assert client.get(_p("/instances")).status_code == 200
    assert client.post(_p("/instances/nope/start")).status_code == 404
    assert client.post(_p("/instances/nope/complete"), json={}).status_code == 404
    down = client.post(_p("/instances/scale-down"), json={"role_id": "r"})
    assert down.status_code == 200


def test_orchestration_pipeline_and_history(client):
    r = client.post(_p("/orchestration/pipeline"), json={"task_id": "t9", "division": "res"})
    assert r.status_code == 200
    assert r.json()["stage_count"] == len(r.json()["events"])
    assert client.get(_p("/orchestration"), params={"task_id": "t9"}).status_code == 200
    assert client.get(_p("/orchestration/stats")).status_code == 200


class FakeStore:
    """A ConfigStore stand-in. `set` answers False the way `ConfigStore.set` does when
    the database write fails (it does not raise); `getdel` takes a key atomically."""

    def __init__(self, set_ok=True):
        self.data: dict = {}
        self.set_ok = set_ok

    def get(self, key, default=None):
        value = self.data.get(key, default)
        return list(value) if isinstance(value, list) else value

    def set(self, key, value):
        if not self.set_ok:
            return False
        self.data[key] = list(value) if isinstance(value, list) else value
        return True

    def delete(self, key):
        self.data.pop(key, None)
        return True

    def getdel(self, key):
        return True, self.data.pop(key, None)


@pytest.fixture
def store(monkeypatch):
    fake = FakeStore()
    monkeypatch.setattr(nucleus, "_config_store", fake)
    monkeypatch.setattr(nucleus, "_DISTRIBUTED_STORE", True)
    return fake


# ── /authority/execute: the boundary that spends a token ─────────────────────


@pytest.fixture
def client_2fa():
    app = FastAPI()
    app.include_router(nucleus.router)
    app.dependency_overrides[nucleus._superadmin] = lambda: TokenPayload(
        sub="root", role="superadmin", two_factor_verified=True
    )
    return TestClient(app)


def _issue(store, token: str, *, action="rebalance", level="execute_approved", expires_in=300.0, op="root"):
    import time

    now = time.time()
    store.data[f"{nucleus._APPROVAL_TOKEN_PREFIX}{token}"] = {
        "action": action,
        "granted_level": level,
        "operator_id": op,
        "created_at": now,
        "expires_at": now + expires_in,
    }
    store.data[nucleus._APPROVAL_STORE_INDEX_KEY] = [*store.data.get(nucleus._APPROVAL_STORE_INDEX_KEY, []), token]


@pytest.mark.parametrize(
    "body",
    [
        {"approval_token": "t"},
        {"action": "rebalance"},
        {"action": "rebalance", "approval_token": "t", "level": "godmode"},
    ],
)
def test_execute_refuses_a_malformed_request(client, store, body):
    assert client.post(_p("/authority/execute"), json=body).status_code == 400


def test_execute_refuses_an_unknown_token(client, store):
    r = client.post(_p("/authority/execute"), json={"action": "rebalance", "approval_token": "nope"})
    assert r.status_code == 403


@pytest.mark.parametrize(
    ("issued", "fragment"),
    [
        ({"action": "other"}, "action mismatch"),
        ({"level": "restricted"}, "level mismatch"),
        ({"expires_in": -1.0}, "expired"),
    ],
)
def test_execute_refuses_a_token_that_does_not_match_and_spends_it(client, store, issued, fragment):
    _issue(store, "tk", **issued)
    body = {"action": "rebalance", "approval_token": "tk", "level": "execute_approved"}
    r = client.post(_p("/authority/execute"), json=body)
    assert r.status_code == 403
    assert fragment in r.json()["detail"]
    # Single use: a refused presentation still retired the token.
    assert client.post(_p("/authority/execute"), json=body).status_code == 403
    assert f"{nucleus._APPROVAL_TOKEN_PREFIX}tk" not in store.data


def test_execute_without_2fa_is_refused_by_the_gate(client, store):
    _issue(store, "tk2")
    r = client.post(_p("/authority/execute"), json={"action": "rebalance", "approval_token": "tk2"})
    assert r.status_code == 403


def test_execute_with_no_registered_handler_is_refused_not_reported_done(client_2fa, store):
    _issue(store, "tk3", action="nucleus-test-unregistered")
    r = client_2fa.post(_p("/authority/execute"), json={"action": "nucleus-test-unregistered", "approval_token": "tk3"})
    assert r.status_code == 500
    assert "No handler registered" in r.json()["detail"]


def test_execute_dispatches_through_the_registered_handler_once(client_2fa, store):
    from api.action_dispatcher import action_dispatcher

    calls: list[dict] = []

    def handler(args, *, operator_id, context):
        calls.append({"args": args, "operator_id": operator_id})
        return {"ok": True}

    action_dispatcher.register("nucleus-test-action", handler)
    try:
        _issue(store, "tk4", action="nucleus-test-action")
        body = {"action": "nucleus-test-action", "approval_token": "tk4", "action_args": {"n": 1}}
        r = client_2fa.post(_p("/authority/execute"), json=body)
        assert r.status_code == 200, r.text
        assert r.json()["dispatched"] is True
        assert len(calls) == 1
        assert client_2fa.post(_p("/authority/execute"), json=body).status_code == 403, "a token is single-use"
        assert len(calls) == 1
    finally:
        action_dispatcher.unregister("nucleus-test-action")


def test_an_approval_that_could_not_be_stored_is_not_handed_out(client, monkeypatch):
    """A token the store refused is unredeemable; handing it out would make the failure
    surface minutes later at execution as "token not found", which reads as a forgery."""
    monkeypatch.setattr(nucleus, "_store_approval", lambda user, token: False)
    r = client.post(_p("/authority/approval"), json={"action": "rebalance", "level": "execute_approved"})
    assert r.status_code == 503
    assert "token" not in r.json()


def _record(op="root"):
    return {"action": "a", "granted_level": "execute_approved", "operator_id": op, "created_at": 1, "expires_at": 2}


class _Tok:
    def __init__(self, token: str, created_at: float = 5, operator_id: str = "root") -> None:
        self.token = token
        self.action = "a"
        self.granted_level = "execute_approved"
        self.operator_id = operator_id
        self.created_at = created_at
        self.expires_at = created_at + 300


ROOT = TokenPayload(sub="root", role="superadmin")


def test_a_refused_store_write_is_reported_as_not_durable(store):
    store.set_ok = False
    assert nucleus._save_approval_store({"t": _record()}) is False
    assert nucleus._store_approval(ROOT, _Tok("t")) is False


def test_a_durable_store_write_is_reported_as_durable(store):
    assert nucleus._save_approval_store({"t": _record()}) is True
    assert nucleus._store_approval(ROOT, _Tok("t2")) is True


def test_a_token_is_spent_once_and_removed_from_the_index(store):
    assert nucleus._store_approval(ROOT, _Tok("t1")) is True
    assert nucleus._consume_approval("t1", ROOT)["operator_id"] == "root"
    assert nucleus._consume_approval("t1", ROOT) is None
    assert "t1" not in store.get(nucleus._APPROVAL_STORE_INDEX_KEY)


def test_a_token_presented_by_another_operator_is_retired_not_honoured(store):
    nucleus._store_approval(ROOT, _Tok("t2", operator_id="alice"))
    assert nucleus._consume_approval("t2", ROOT) is None
    assert nucleus._consume_approval("t2", TokenPayload(sub="alice", role="superadmin")) is None


def test_issuing_a_token_cannot_resurrect_one_already_spent(store, monkeypatch):
    """Issuance used to load every token and write every one back. A worker that took
    its snapshot before another worker spent T would write T back after it was spent,
    and T could authorise a second execution. Reproduced here deterministically by
    handing issuance the pre-consumption snapshot."""
    nucleus._store_approval(ROOT, _Tok("spent", created_at=1))
    snapshot = nucleus._load_approval_store()
    assert nucleus._consume_approval("spent", ROOT) is not None
    monkeypatch.setattr(nucleus, "_load_approval_store", lambda: dict(snapshot))
    stored = nucleus._store_approval(ROOT, _Tok("fresh", created_at=2))
    assert nucleus._consume_approval("spent", ROOT) is None, "a spent approval was written back"
    assert stored is True
    assert nucleus._consume_approval("fresh", ROOT) is not None


def test_distributed_issue_exception_does_not_claim_file_fallback_durability(store, monkeypatch):
    """A distributed deployment must not mint a token in a local file on a store exception."""
    store.set = lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("database unavailable"))
    file_fallback = []
    monkeypatch.setattr(nucleus, "_save_approval_file", lambda value: file_fallback.append(value) or True)

    assert nucleus._store_approval(ROOT, _Tok("unwritable")) is False
    assert file_fallback == []


def test_distributed_consume_exception_never_redeems_a_stale_file_copy(store, monkeypatch):
    """After a distributed take has happened, an index error must not replay a file copy."""
    token_record = _record(op="root")
    store.getdel = lambda _key: (True, token_record)
    store.get = lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("index unavailable"))
    file_reads = []
    monkeypatch.setattr(nucleus, "_load_approval_store", lambda: file_reads.append(True) or {"stale": token_record})

    assert nucleus._consume_approval("stale", ROOT) is None
    assert file_reads == []


def test_file_store_refuses_to_consume_if_retirement_is_not_durable(store, monkeypatch):
    """A token whose removal cannot be stored must not authorize an execution."""
    monkeypatch.setattr(nucleus, "_DISTRIBUTED_STORE", False)
    token_record = _record(op="root")
    monkeypatch.setattr(nucleus, "_load_approval_store", lambda: {"file-token": token_record})
    monkeypatch.setattr(nucleus, "_save_approval_store", lambda _value: False)

    assert nucleus._consume_approval("file-token", ROOT) is None


def test_the_store_evicts_the_oldest_token_at_capacity(store, monkeypatch):
    monkeypatch.setattr(nucleus, "_APPROVAL_STORE_MAX", 1)
    nucleus._store_approval(ROOT, _Tok("old", created_at=1))
    stored = nucleus._store_approval(ROOT, _Tok("new", created_at=5))
    assert set(nucleus._load_approval_store()) == {"new"}
    assert nucleus._consume_approval("old", ROOT) is None, "an evicted token must not stay redeemable"
    assert stored is True


class TakingStore(FakeStore):
    """A FakeStore with `getdel`, and a hook that lets "another worker" act the moment
    this worker has read the token key — between its read and anything it does next."""

    def __init__(self, atomic=True):
        super().__init__()
        self.atomic = atomic
        self.on_read = None

    def _after_read(self, key):
        hook, self.on_read = self.on_read, None
        if hook is not None and key.startswith(nucleus._APPROVAL_TOKEN_PREFIX):
            hook()

    def get(self, key, default=None):
        value = super().get(key, default)
        self._after_read(key)
        return value

    def getdel(self, key):
        if not self.atomic:
            return False, None
        value = self.data.pop(key, None)
        self._after_read(key)
        return True, value


@pytest.fixture
def taking_store(monkeypatch):
    fake = TakingStore()
    monkeypatch.setattr(nucleus, "_config_store", fake)
    monkeypatch.setattr(nucleus, "_DISTRIBUTED_STORE", True)
    return fake


def test_two_workers_presenting_one_token_cannot_both_spend_it(taking_store):
    """`_consume_approval` read the token with `get()` and removed it with `delete()`,
    and said in a comment that "the first delete wins, the second finds nothing". A
    second worker arriving between the two read it too, and both executions ran."""
    nucleus._store_approval(ROOT, _Tok("race"))
    other: list = []
    taking_store.on_read = lambda: other.append(nucleus._consume_approval("race", ROOT))
    mine = nucleus._consume_approval("race", ROOT)
    assert other, "the second worker never ran, so this test proved nothing"
    winners = [r for r in (mine, other[0]) if r is not None]
    assert len(winners) == 1, f"one approval authorised {len(winners)} executions"


def test_a_store_that_cannot_take_atomically_refuses_and_keeps_the_token(taking_store):
    """No atomic take means no consumption: the token is refused, not spent, and is
    redeemable once the store can take it again."""
    taking_store.atomic = False
    nucleus._store_approval(ROOT, _Tok("t3"))
    assert nucleus._consume_approval("t3", ROOT) is None
    assert f"{nucleus._APPROVAL_TOKEN_PREFIX}t3" in taking_store.data
    taking_store.atomic = True
    assert nucleus._consume_approval("t3", ROOT) is not None
    assert nucleus._consume_approval("t3", ROOT) is None


def test_issue_and_spend_through_the_real_config_store_on_sqlite(tmp_path, monkeypatch, client_2fa):
    """The same contract against `core.config_store.ConfigStore` on a real SQLite file
    (no Redis), so `set`'s False-on-no-DB and `getdel`'s row-count rule are the real ones."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from api.action_dispatcher import action_dispatcher
    from core.config_store import ConfigStore
    from database.models import ConfigStore as Model

    engine = create_engine(f"sqlite:///{tmp_path / 'cfg.db'}", future=True)
    Model.__table__.create(engine)
    factory = sessionmaker(bind=engine, future=True)
    real = ConfigStore()
    real._redis = lambda: None
    real._db_session = lambda: factory()
    monkeypatch.setattr(nucleus, "_config_store", real)
    monkeypatch.setattr(nucleus, "_DISTRIBUTED_STORE", True)

    calls: list = []
    action_dispatcher.register("nucleus-real-store", lambda args, *, operator_id, context: calls.append(1))
    try:
        issued = client_2fa.post(_p("/authority/approval"), json={"action": "nucleus-real-store"})
        assert issued.status_code == 200, issued.text
        body = {"action": "nucleus-real-store", "approval_token": issued.json()["token"]}
        assert client_2fa.post(_p("/authority/execute"), json=body).status_code == 200
        assert client_2fa.post(_p("/authority/execute"), json=body).status_code == 403
        assert calls == [1]

        real._db_session = lambda: None  # the config database becomes unreachable
        refused = client_2fa.post(_p("/authority/approval"), json={"action": "nucleus-real-store"})
        assert refused.status_code == 503
        assert "token" not in refused.json()
    finally:
        action_dispatcher.unregister("nucleus-real-store")


def test_a_database_outage_at_consumption_refuses_rather_than_spending_from_the_cache(tmp_path, monkeypatch):
    """With the config database unreachable, `getdel` answers "no database", and the
    old fallback read the token from the Redis cache with `get()` and deleted only the
    cache copy (the database half of `delete()` failed). The row survived, so once the
    database came back the same token authorised a second execution. A store that
    cannot take atomically now refuses: the token is not spent, and stays valid for a
    retry once the database answers."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from core.config_store import ConfigStore
    from database.models import ConfigStore as Model

    class FakeRedis:
        def __init__(self):
            self.data: dict = {}

        def get(self, k):
            return self.data.get(k)

        def set(self, k, v):
            self.data[k] = v

        def delete(self, k):
            self.data.pop(k, None)

        def publish(self, *_a):
            pass

    engine = create_engine(f"sqlite:///{tmp_path / 'cfg.db'}", future=True)
    Model.__table__.create(engine)
    factory = sessionmaker(bind=engine, future=True)
    redis = FakeRedis()
    real = ConfigStore()
    real._redis = lambda: redis
    real._db_session = lambda: factory()
    monkeypatch.setattr(nucleus, "_config_store", real)
    monkeypatch.setattr(nucleus, "_DISTRIBUTED_STORE", True)

    assert nucleus._store_approval(ROOT, _Tok("outage")) is True
    real._db_session = lambda: None  # the config database becomes unreachable
    during = nucleus._consume_approval("outage", ROOT)
    real._db_session = lambda: factory()  # ...and comes back
    after = nucleus._consume_approval("outage", ROOT)
    spent = [r for r in (during, after) if r is not None]
    assert len(spent) == 1, f"one approval authorised {len(spent)} executions across a database outage"
    assert during is None, "a token must not be spent from the cache while the database cannot decide"
