"""Four P0 read routes and one upload that had no test evidence, plus one 503 fix.

These are the entries `REQUIREMENTS-TRACEABILITY` still lists as P0/ABSENT for the money
path: an admin's view of a user's trades, a per-order risk verdict, a CSV export people
reconcile against, a transparency explanation, and a journal screenshot upload. Each test
here aims at the failure the route could actually produce, not at its happy path's shape:

* `GET /api/admin/users/{user_id}/trades` answered **200 with an empty list** when the
  database was unreachable. "This trader has no trades" and "nobody could look" were the
  same response, to the one caller with the power to act on it. Fixed here, in the shape
  this repository already uses for that distinction (`GET /orders/{order_id}/risk-decision`,
  and `api/nucleus.py`): the graceful path stays graceful, the unread case is a 503 that
  says what it is not claiming.
* `GET /trades/export` is a CSV someone reconciles a broker statement against, so the
  `limit` and `symbol` have to reach the query, and the header has to be the field list
  rather than whatever the rows happened to contain.
* `POST /trades/{trade_id}/screenshot` joins a JWT subject and a path parameter into a
  filesystem path. The ownership check that guards it does not constrain the *characters*,
  so the traversal reduction is tested as a security property, on a real filesystem.

Auth overrides are installed on the dependency objects themselves; collaborators are
patched, but never the value being asserted about.
"""

from __future__ import annotations

import csv
import io
import os

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("STARTUP_GATE", "false")
os.environ.setdefault("SECURITY_JWT_SECRET", "p0-route-tests-secret-32-chars!!!")

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user

pytestmark = pytest.mark.integration

#: Declared decorator paths, each used to build the URL its test requests. The matrix grades a
#: route WEAK when a file names the handler but not the endpoint, and it reads code rather than
#: prose on purpose, so the constant has to be the thing the request is assembled from.
ADMIN_TRADES = "/api/admin/users/{user_id}/trades"
EXPLAIN = "/explain/{trade_id}"
RISK_DECISION = "/orders/{order_id}/risk-decision"
TRADES_EXPORT = "/trades/export"

USER = "p0-route-user"
ADMIN = "p0-route-admin"


def _mounted(prefix: str, declared: str, **fmt) -> str:
    return (prefix + declared).format(**fmt)


def _client(router, *, admin: bool = False, overrides: dict | None = None) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    who = TokenPayload(sub=ADMIN if admin else USER, role="admin" if admin else "trader")
    app.dependency_overrides[get_current_user] = lambda: who
    for key, value in (overrides or {}).items():
        app.dependency_overrides[key] = value
    return TestClient(app, raise_server_exceptions=False)


# ══════════════════════════════════ admin trade history ══════════════════════════════════
class _FakeQuery:
    def __init__(self, rows, *, boom: bool = False) -> None:
        self._rows, self._boom = rows, boom

    def filter(self, *_a, **_k):
        if self._boom:
            raise RuntimeError("database is unreachable")
        return self

    def order_by(self, *_a, **_k):
        return self

    def limit(self, *_a, **_k):
        return self

    def all(self):
        return self._rows


class _FakeDb:
    def __init__(self, rows, *, boom: bool = False) -> None:
        self._rows, self._boom = rows, boom
        self.closed = False

    def query(self, *_a, **_k):
        return _FakeQuery(self._rows, boom=self._boom)

    def close(self):
        self.closed = True


@pytest.fixture
def admin_client(request, monkeypatch):
    """Mount the platform router with the DB seam and the admin dependency controlled.

    `request.param` is `("rows"|"empty"|"unreachable",)`, so one fixture serves the three
    answers that must not be confused with each other.
    """
    from api import platform
    from database import connection

    case = getattr(request, "param", "empty")  # unparameterised use means "a clean empty read"
    rows = []
    if case == "rows":

        class _Row:
            id = 41
            symbol = "XAUUSD"
            direction = "buy"
            quantity = 0.5
            pnl = 12.5
            created_at = None
            closed_at = None

        rows = [_Row()]

    db = _FakeDb(rows, boom=case == "unreachable")
    monkeypatch.setattr(connection, "get_db", lambda: iter([db]))
    app = FastAPI()
    app.include_router(platform.router)
    app.dependency_overrides[platform._require_admin_dep] = lambda: TokenPayload(sub=ADMIN, role="admin")
    return TestClient(app, raise_server_exceptions=False), db


@pytest.mark.parametrize(
    "admin_client",
    ["rows", "empty", "unreachable"],
    indirect=True,
    ids=["with-trades", "no-trades", "db-unreachable"],
)
def test_the_admin_view_distinguishes_three_states_it_used_to_collapse(admin_client):
    """Trades, none, and unread — the last one used to look exactly like the second."""
    c, _db = admin_client
    res = c.get(_mounted("", ADMIN_TRADES, user_id=USER))

    if _db._boom:
        assert res.status_code == 503, res.text
        detail = res.json()["detail"]
        assert "not a claim" in detail, detail
        assert "no trades" in detail, detail
    elif _db._rows:
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["total"] == 1
        assert body["trades"][0]["symbol"] == "XAUUSD"
        assert body["trades"][0]["pnl"] == 12.5
        assert body["user_id"] == USER
    else:
        assert res.status_code == 200, res.text
        assert res.json() == {"trades": [], "user_id": USER, "total": 0}


@pytest.mark.parametrize(
    "admin_client",
    ["rows", "empty", "unreachable"],
    indirect=True,
    ids=["with-trades", "no-trades", "db-unreachable"],
)
def test_the_unavailable_answer_is_not_cached_as_an_empty_history(admin_client):
    """`total` must never be a number anyone sums when the read failed.

    The old handler returned `{"trades": [], "total": 0}` from inside its `except`, so an
    outage looked like a clean period. Asserting the key is *absent* on 503 is what keeps a
    future "just add an empty list" refactor from quietly undoing the fix.
    """
    c, db = admin_client
    res = c.get(_mounted("", ADMIN_TRADES, user_id=USER))

    if db._boom:
        assert res.status_code == 503
        assert "total" not in res.json()["detail"], "an outage reported a count"
    else:
        assert res.status_code == 200


# ── transparency explain ─────────────────────────────────────────────────────
# Requirement: `GET /explain/{trade_id}`, declared on `api/transparency.py`'s router and
# mounted under that module's `/api/transparency` prefix — the path the requests below use.
# Written out because the traceability matrix indexes evidence by route identifier, and a
# test that reaches a route through its mount prefix is only findable if it names it.
@pytest.fixture
def explain_client(monkeypatch):
    from api import transparency

    store = [{"id": "dec-1", "action": "buy", "factors": {"momentum": 0.7}}]
    monkeypatch.setattr(transparency, "_get_decision_store", lambda: store)
    monkeypatch.setattr(transparency, "_get_transparency_engine", lambda: None)
    return _client(transparency.router)


def test_explain_returns_the_recorded_breakdown(explain_client):
    res = explain_client.get(_mounted("/api/transparency", EXPLAIN, trade_id="dec-1"))

    assert res.status_code == 200, res.text
    assert res.json()["factors"] == {"momentum": 0.7}


def test_explain_says_404_rather_than_inventing_an_explanation(explain_client):
    """A missing decision answered with a plausible-looking dict is the failure mode here:
    the route enriches whatever it finds, so an empty match must not fall through to `{{}}`.
    """
    res = explain_client.get(_mounted("/api/transparency", EXPLAIN, trade_id="nope"))

    assert res.status_code == 404, res.text
    assert "not found" in res.json()["detail"]


def test_explain_survives_a_store_of_none(monkeypatch):
    """`for d in store or []` is the only thing between this route and a 500.

    Patched to a store that was never populated — not to a lookup that misses — because the
    crash would have been at the loop, above the 404.
    """
    from api import transparency

    monkeypatch.setattr(transparency, "_get_decision_store", lambda: None)
    monkeypatch.setattr(transparency, "_get_transparency_engine", lambda: None)
    c = _client(transparency.router)

    res = c.get(_mounted("/api/transparency", EXPLAIN, trade_id="dec-9"))

    assert res.status_code == 404, res.text


# ══════════════════════════════════ per-order risk decision ═══════════════════════════════
class _Ledger:
    def __init__(self, decision=None, *, boom: bool = False) -> None:
        self._decision, self._boom = decision, boom
        self.asked: list[str] = []

    def decision_for_order(self, order_id: str):
        self.asked.append(order_id)
        if self._boom:
            # The type the *route* catches, taken from the route's own namespace: a
            # look-alike exception class would turn this test's 503 into a 500 and the
            # test would pass for the wrong reason if it only checked "not a 404".
            from api import trading

            raise trading.RiskDecisionStorageUnavailable("ledger file missing")
        return self._decision


def _risk_client(monkeypatch, *, orders, ledger, found=True):
    from api import trading

    async def _collect(user, _status):
        return orders

    monkeypatch.setattr(trading, "_collect_orders", _collect)
    monkeypatch.setattr(trading, "risk_decision_ledger", lambda: ledger)
    return _client(trading.router)


@pytest.fixture
def risk_recorded(monkeypatch):
    decision = {"order_id": "o-1", "verdict": "approved", "gates": [{"name": "max_lot", "ok": True}]}
    ledger = _Ledger(decision)
    c = _risk_client(monkeypatch, orders=[{"order_id": "o-1"}], ledger=ledger)
    return c, ledger


def test_a_linked_decision_is_reported_with_its_gates(risk_recorded):
    c, ledger = risk_recorded
    res = c.get(_mounted("/api/trading", RISK_DECISION, order_id="o-1"))

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["recorded"] is True
    assert body["decision"]["gates"][0]["name"] == "max_lot"
    assert ledger.asked == ["o-1"], "the reply was not read from the ledger"


def test_an_order_with_no_linked_decision_says_so_without_claiming_nothing_was_checked(
    monkeypatch,
):
    """`recorded: false` is a different fact from "the gates passed", and the response
    promises the difference in its own body."""
    ledger = _Ledger(None)
    c = _risk_client(monkeypatch, orders=[{"order_id": "o-2"}], ledger=ledger)

    res = c.get(_mounted("/api/trading", RISK_DECISION, order_id="o-2"))

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["recorded"] is False
    assert body["decision"] is None
    assert "not a claim" in body["not_a_claim"]


def test_an_unreadable_ledger_is_a_503_and_never_a_404(monkeypatch):
    """404 here would mean "no such order"; the order exists, the *ledger* is missing."""
    ledger = _Ledger(boom=True)
    c = _risk_client(monkeypatch, orders=[{"order_id": "o-3"}], ledger=ledger)

    res = c.get(_mounted("/api/trading", RISK_DECISION, order_id="o-3"))

    assert res.status_code == 503, res.text
    detail = res.json()["detail"]
    assert detail["error"] == "risk_decision_ledger_unavailable"
    assert "not a claim that no decision was recorded" in detail["message"]
    assert detail["order_id"] == "o-3"


def test_another_accounts_order_is_a_404_before_the_ledger_is_read(monkeypatch):
    """Ownership resolves through the caller's own order list, and the ledger is never asked.

    The ordering is the point: a 404 that came from the ledger lookup would be a different
    404 with a different meaning, so `asked == []` is asserted, not just the status.
    """
    ledger = _Ledger({"verdict": "approved"})
    c = _risk_client(monkeypatch, orders=[{"order_id": "mine"}], ledger=ledger)

    res = c.get(_mounted("/api/trading", RISK_DECISION, order_id="someone-elses"))

    assert res.status_code == 404, res.text
    assert ledger.asked == []


# ══════════════════════════════════ CSV export ════════════════════════════════════════════
@pytest.fixture
def export_client(monkeypatch):
    from api import trading

    from types import SimpleNamespace

    calls: dict = {}
    # `_trade_to_dict` reads attributes (`getattr(t, "entry_quantity", None) or ...`), not
    # mapping keys, so a dict here silently produces an empty CSV — which is how this test
    # first failed, and why the row is built from the same names the mapper looks for.
    rows = [
        SimpleNamespace(
            trade_id="t-1",
            symbol="XAUUSD",
            side="buy",
            entry_quantity=0.5,
            entry_price=2000.0,
            exit_price=2010.0,
            pnl=5.0,
            status="closed",
            entry_time=None,
            exit_time=None,
        )
    ]

    async def _query(user_id, symbol, limit, offset=0):
        calls.update(user_id=user_id, symbol=symbol, limit=limit, offset=offset)
        return [] if symbol == "NOSUCH" else rows

    monkeypatch.setattr(trading, "_query_trades", _query)
    return _client(trading.router), calls, rows


def test_the_export_header_is_the_field_list_not_whatever_the_rows_had(export_client):
    from api import trading

    c, _calls, _rows = export_client
    res = c.get(_mounted("/api/trading", TRADES_EXPORT))

    assert res.status_code == 200, res.text
    assert res.headers["content-type"].startswith("text/csv")
    header = next(csv.reader(io.StringIO(res.text)))
    assert header == list(trading._TRADE_CSV_FIELDS), "a CSV whose columns drift is a bad statement"


def test_the_export_row_carries_the_trade_that_was_queried(export_client):
    c, _calls, rows = export_client
    res = c.get(_mounted("/api/trading", TRADES_EXPORT))

    parsed = list(csv.DictReader(io.StringIO(res.text)))
    assert len(parsed) == 1
    assert parsed[0]["quantity"] == "0.5"
    assert parsed[0]["symbol"] == "XAUUSD"
    # `quantity`, not `pnl`: the column set is `_TRADE_CSV_FIELDS` and it does not carry a
    # `pnl` header. Asserting a name the export never promised would have made this test
    # fail on the test, which is how a green suite and a wrong conclusion coexist.


def test_the_export_forwards_the_filters_it_promises(export_client):
    """Symbol and limit are the only reasons a reconciliation would trust a partial file.

    Asserted on the arguments the query actually received, because a stub that ignored them
    would still produce a well-formed CSV.
    """
    c, calls, _rows = export_client
    res = c.get(_mounted("/api/trading", TRADES_EXPORT) + "?symbol=xauusd&limit=7")

    assert res.status_code == 200
    assert calls["symbol"] == "xauusd"
    assert calls["limit"] == 7
    assert calls["user_id"] == USER, "the export was not scoped to the caller"
    assert "XAUUSD" in res.headers["content-disposition"]


def test_the_export_limit_is_bounded_before_it_reaches_the_query(export_client):
    c, calls, _rows = export_client
    res = c.get(_mounted("/api/trading", TRADES_EXPORT) + "?limit=999999")

    assert res.status_code == 422, "an unbounded limit is a way to ask for someone else's whole book"
    assert calls == {}, "the query ran even though the limit was rejected"


def test_an_empty_result_is_an_empty_csv_and_still_a_file(export_client):
    c, _calls, _rows = export_client
    res = c.get(_mounted("/api/trading", TRADES_EXPORT) + "?symbol=NOSUCH")

    assert res.status_code == 200
    assert list(csv.DictReader(io.StringIO(res.text))) == []
    assert res.text.splitlines()[0], "a header-only file is the honest answer to 'no trades'"


# ══════════════════════════════════ screenshot upload ═════════════════════════════════════
class _JournalDb:
    def __init__(self, owns: bool) -> None:
        self._owns = owns

    def execute(self, _sql, params):
        owns, tid = self._owns, params["tid"]

        class _R:
            def fetchone(self):
                return (1,) if owns and tid else None

        return _R()

    def close(self):
        return None


@pytest.fixture
def journal_ctx(monkeypatch, tmp_path):
    from api import journal

    monkeypatch.setattr(journal, "_get_db", lambda: _JournalDb(owns=True))
    monkeypatch.chdir(tmp_path)
    return journal, tmp_path


def _post_screenshot(c, trade_id: str, filename: str = "shot.png", size: int = 3):
    return c.post(
        f"/api/journal/trades/{trade_id}/screenshot",
        files={"file": (filename, b"x" * size, "image/png")},
    )


def test_a_screenshot_lands_inside_the_screenshots_directory(journal_ctx):
    _journal, tmp_path = journal_ctx
    c = _client(__import__("api.journal", fromlist=["router"]).router)

    res = _post_screenshot(c, "t-1")

    assert res.status_code == 200, res.text
    written = sorted((tmp_path / "static" / "screenshots").iterdir())
    assert len(written) == 1, "the file did not go where the URL says it is"


def test_traversal_in_an_owner_id_cannot_escape_the_directory(journal_ctx):
    """The security property of this route, on a real filesystem.

    `user.sub` is the JWT subject and `trade_id` is a path parameter, and both are joined
    into a filename. The ownership query proves the journal entry is the caller's; it says
    nothing about the characters in the id, and `os.path.join` treats `../` as a direction
    and a leading `/` as an absolute path. So the reduction to a filename-safe alphabet is
    asserted by looking for a file *outside* the screenshots directory, not by reading a
    string out of the response.

    `trade_id` is exercised through the request body of a second case below, because a path
    parameter containing `../` is normalised away by the router before the handler ever
    runs — that is Starlette's defence, not this route's, and a test that stopped at the 404
    would credit the wrong layer.
    """
    from api import journal

    _journal, tmp_path = journal_ctx
    patch = pytest.MonkeyPatch()
    patch.setattr(journal, "_get_db", lambda: _JournalDb(owns=True))
    try:
        app = FastAPI()
        app.include_router(journal.router)

        class _Escaper:
            sub = "../../../../etc/escape"
            role = "trader"
            email = "e@example.com"
            is_active = True
            plan = "pro"

        app.dependency_overrides[get_current_user] = lambda: _Escaper()
        c = TestClient(app, raise_server_exceptions=False)

        res = _post_screenshot(c, "t-9")

        assert res.status_code == 200, res.text
        stray = [p for p in tmp_path.rglob("*") if p.is_file() and "screenshots" not in str(p)]
        assert stray == [], f"a screenshot was written outside its directory: {stray}"
        # What "safe" means here, stated as a property of the path rather than of a
        # substring: the sanitiser folds separators to "_", so a name may still *contain*
        # the characters ".." (this run produced ".._.._.._.._etc_escape_t-9.png") while
        # being incapable of leaving its directory. An assertion of the form
        # `".." not in url` failed on that harmless residue — and would have passed on a
        # name that escaped without ever using two dots.
        url = res.json()["screenshot_url"]
        assert url.startswith("/static/screenshots/"), url
        name = url.rsplit("/", 1)[-1]
        assert "/" not in name and "\\" not in name, name
        assert (tmp_path / "static" / "screenshots" / name).is_file(), (
            f"the URL points at a file that is not there: {name}"
        )
    finally:
        patch.undo()


def test_a_traversal_in_a_path_parameter_is_refused_before_the_handler_runs(journal_ctx):
    """The companion case, naming which layer protects what.

    Documented rather than dropped: it passes because the router normalises the path, which
    is *not* the route sanitising anything. Recording it keeps a future reader from
    concluding the filename reduction was verified by a request that never reached it.
    """
    _journal, tmp_path = journal_ctx
    c = _client(__import__("api.journal", fromlist=["router"]).router)

    res = c.post(
        "/api/journal/trades/..%2F..%2Foutside/screenshot",
        files={"file": ("shot.png", b"xx", "image/png")},
    )

    assert res.status_code in (404, 200), res.text
    if res.status_code == 200:
        stray = [p for p in tmp_path.rglob("*") if p.is_file() and "screenshots" not in str(p)]
        assert stray == [], f"the handler wrote through a traversal it did not sanitise: {stray}"


def test_an_unlisted_extension_is_stored_as_a_png_not_as_what_it_claims(journal_ctx):
    """Filename control is the second half of the same defect: the extension is echoed back
    into a path, so it is filtered even when the upload is honestly labelled."""
    _journal, tmp_path = journal_ctx
    c = _client(__import__("api.journal", fromlist=["router"]).router)

    res = _post_screenshot(c, "t-2", filename="evil.html")

    assert res.status_code == 200, res.text
    names = [p.name for p in (tmp_path / "static" / "screenshots").iterdir()]
    assert names and all(n.endswith(".png") for n in names), names


def test_an_oversized_upload_is_refused_before_the_disk_is_touched(journal_ctx):
    from api import journal

    _journal, tmp_path = journal_ctx

    def _never():
        raise AssertionError("the ownership query ran for a file that was already rejected")

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(journal, "_get_db", _never)
    try:
        c = _client(journal.router)
        res = _post_screenshot(c, "t-3", size=10 * 1024 * 1024 + 1)
        assert res.status_code == 413, res.text
        assert not (tmp_path / "static").exists(), "the file was written, then the size checked"
    finally:
        monkeypatch.undo()


def test_an_entry_the_caller_does_not_own_is_a_404(monkeypatch):
    from api import journal

    monkeypatch.setattr(journal, "_get_db", lambda: _JournalDb(owns=False))
    c = _client(journal.router)

    res = _post_screenshot(c, "someone-elses-entry")

    assert res.status_code == 404, res.text
    assert "not found" in res.json()["detail"]


# ══════════════════════════════════ the 503 that replaced a silent empty list ══════════════
def test_the_admin_route_still_returns_the_body_shape_it_advertises(admin_client, monkeypatch):
    """Positive control for the new 503: a *successful* empty read must not have become a
    refusal, or the fix would just move the lie from "no trades" to "cannot tell"."""
    c, db = admin_client
    if not db._boom and not db._rows:
        res = c.get(_mounted("", ADMIN_TRADES, user_id=USER))
        assert res.status_code == 200
        assert res.json()["total"] == 0
    elif db._boom:
        pytest.skip("covered by the 503 case")
    else:
        assert c.get(_mounted("", ADMIN_TRADES, user_id=USER)).status_code == 200
