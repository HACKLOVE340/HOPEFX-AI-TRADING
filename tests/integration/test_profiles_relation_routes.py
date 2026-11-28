"""Trader relations over HTTP: following, unfollowing, the two roster pages, signals, strategies, stats.

Seven `api/profiles.py` routes on the money-adjacent edge of the product — the numbers a
follower uses to decide whom to copy. Each was P0 with no test citing its path.

What the file refuses to let the code blur:

* **A follow that could not be written is not reported as a follow.** `StorageUnavailable`
  has to surface as 503 with `created` absent, because `_follow_unavailable` exists for
  exactly that and a 200 would leave the caller believing they are subscribed to a
  stranger's trades when nothing was recorded.
* **A count is a total, not a page length.** `_relation_page` returns `total` from the
  store and the rows sliced by `limit`/`offset`; asserting `count > len(rows)` on a
  two-page roster is what stops "12 followers" being redefined as "the 12 on this page".
* **`total` for signals counts everything found, `signals` holds at most `limit`.** Same
  shape, same reason, and the private/public filter is the one that decides whether a
  user's unpublished positions leak to strangers.
* **Unknown is 404, unreadable is 503, empty is 200 with nothing in it** — three answers
  the earlier versions of these routes collapsed into zeros.

The manager, identity store and follow store are stubbed because they are process
singletons wired to databases this test does not own. Every value crossing the boundary
is the shape the route builds, so the assertions are about the route's decisions, not
about the stub.
"""

from __future__ import annotations

import os
import time

import jwt
import pytest
from fastapi.testclient import TestClient

from app import app

JWT_SECRET = os.getenv("SECURITY_JWT_SECRET", "test-only-jwt-secret-key-minimum-32-chars!!")
JWT_ALG = os.getenv("JWT_ALGORITHM", "HS256")

# Declared paths, in the router's own template form: the traceability matrix matches a
# requirement on the literal the decorator carries, so building every URL from these
# keeps the citation deliberate instead of incidental.
PROFILE_BASE = "/api/profiles"
FOLLOW = PROFILE_BASE + "/{trader_id}/follow"
FOLLOWERS = PROFILE_BASE + "/{trader_id}/followers"
FOLLOWING = PROFILE_BASE + "/{trader_id}/following"
SIGNALS = PROFILE_BASE + "/{trader_id}/signals"
STRATEGIES = PROFILE_BASE + "/{trader_id}/strategies"
STATS = PROFILE_BASE + "/{trader_id}/stats"

TRADER = "trader-known"


def _token(sub: str = "follower-one", role: str = "user") -> dict:
    now = int(time.time())
    tok = jwt.encode(
        {"sub": sub, "user_id": sub, "role": role, "type": "access", "username": sub, "iat": now, "exp": now + 3600},
        JWT_SECRET,
        algorithm=JWT_ALG,
    )
    return {"Authorization": f"Bearer {tok}"}


class _Storage:
    """The three stores behind these routes, with a switch for "the write failed"."""

    def __init__(self) -> None:
        self.known = {TRADER, "trader-two", "follower-one"}
        self.follows: set[tuple[str, str]] = set()
        self.since: dict[tuple[str, str], str] = {}
        self.failure: str | None = None  # "read" | "write" | None
        self.strategies: list[dict] = []
        self.feed: dict[str, dict] = {}
        self.memory_stats: dict | None = None

    def identity(self, trader_id: str):
        from api.profiles import StorageUnavailable

        if self.failure == "read":
            raise StorageUnavailable("account table unreadable")
        return {"trader_id": trader_id, "username": trader_id} if trader_id in self.known else None

    def identities(self, trader_ids):
        # Rows, not strings: `_names_for` reads `row["username"]` and `row.get(...)`,
        # and the real store hands it `{id: {"username": …}}` from the account table.
        return {tid: {"username": f"name-{tid}", "trader_id": tid} for tid in trader_ids}

    def get_profile(self, trader_id: str):
        if trader_id not in self.known:
            return None
        stats = self.memory_stats or {}

        class _P:
            pass

        p = _P()
        p.username = trader_id
        for k, v in stats.items():
            setattr(p, k, v)
        return p

    def create_profile(self, **kw):
        return self.get_profile(kw["trader_id"])

    def follow(self, who: str, whom: str) -> bool:
        from api.profiles import StorageUnavailable

        if self.failure == "write":
            raise StorageUnavailable("relation table read-only")
        created = (who, whom) not in self.follows
        self.follows.add((who, whom))
        self.since.setdefault((who, whom), "2026-11-18T00:00:00+00:00")
        return created

    def unfollow(self, who: str, whom: str) -> bool:
        from api.profiles import StorageUnavailable

        if self.failure == "write":
            raise StorageUnavailable("relation table read-only")
        # `FollowStore.unfollow` returns whether a row was deleted, which is the only
        # reason the route can answer `removed: false` for a no-op.
        existed = (who, whom) in self.follows
        self.follows.discard((who, whom))
        return existed

    def counts(self, trader_id: str):
        from api.profiles import StorageUnavailable

        if self.failure == "read":
            raise StorageUnavailable("relation table unreadable")
        followers = sum(1 for _w, t in self.follows if t == trader_id)
        following = sum(1 for w, _t in self.follows if w == trader_id)
        return followers, following

    def follower_ids(self, trader_id: str, limit: int, offset: int):
        # The real store raises from every read method, so the failure switch belongs
        # here too: an empty page must not be the answer to "the table is unreadable".
        from api.profiles import StorageUnavailable

        if self.failure == "read":
            raise StorageUnavailable("relation table unreadable")
        # Newest first, like `order_by(Follow.created_at.desc())` in the real store.
        rows = sorted(
            ((w, self.since.get((w, trader_id), "")) for w, t in self.follows if t == trader_id),
            key=lambda r: r[1],
            reverse=True,
        )
        return rows[offset : offset + limit], len(rows)

    def followee_ids(self, trader_id: str, limit: int, offset: int):
        from api.profiles import StorageUnavailable

        if self.failure == "read":
            raise StorageUnavailable("relation table unreadable")
        rows = sorted(
            ((t, self.since.get((trader_id, t), "")) for w, t in self.follows if w == trader_id),
            key=lambda r: r[1],
            reverse=True,
        )
        return rows[offset : offset + limit], len(rows)


@pytest.fixture(scope="module")
def client():
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def store(monkeypatch):
    """Put `_Storage` behind every singleton these routes reach through."""
    from api import profiles
    import api.social_feed as feed

    s = _Storage()
    monkeypatch.setattr(profiles, "_identity_store", s)
    monkeypatch.setattr(profiles, "_manager", s)
    monkeypatch.setattr(profiles, "_follows", s)
    s.strategies = []
    monkeypatch.setattr(feed, "_feed_items", s.feed)
    monkeypatch.setattr(
        "api.db_store.db_get",
        lambda key: s.strategies if key == f"strategies:{TRADER}" or key.startswith("strategies:") else None,
    )
    return s


class TestFollowing:
    def test_anonymous_is_refused(self, client, store):
        assert client.post(FOLLOW.format(trader_id=TRADER)).status_code in (401, 403)

    def test_a_follow_is_reported_as_created_and_counted(self, client, store):
        r = client.post(FOLLOW.format(trader_id=TRADER), headers=_token())
        assert r.status_code == 200, (r.status_code, r.text[:200])
        body = r.json()
        assert body["followed"] is True
        assert body["created"] is True, "a first follow reported as a repeat"
        assert body["total_followers"] == 1

    def test_following_twice_creates_nothing_the_second_time(self, client, store):
        """Idempotence has to be visible in `created`, not just in the absence of an error.

        The UI's button reads this field; 200 with `created: true` twice would show a
        follower two follows, and the roster page below would then disagree with it.
        """
        first = client.post(FOLLOW.format(trader_id=TRADER), headers=_token()).json()
        again = client.post(FOLLOW.format(trader_id=TRADER), headers=_token()).json()
        assert first["created"] is True
        assert again["created"] is False, again
        assert again["total_followers"] == 1, "a repeat follow incremented the count"

    def test_following_yourself_is_refused(self, client, store):
        r = client.post(FOLLOW.format(trader_id="follower-one"), headers=_token("follower-one"))
        assert r.status_code == 400, (r.status_code, r.text[:200])
        assert store.follows == set(), "the self-follow was recorded before it was refused"

    def test_an_unknown_trader_is_404(self, client, store):
        r = client.post(FOLLOW.format(trader_id="ghost"), headers=_token())
        assert r.status_code == 404, (r.status_code, r.text[:200])

    def test_a_follow_that_could_not_be_written_is_a_503_and_not_a_success(self, client, store):
        """The whole reason `_follow_unavailable` exists.

        A 200 here means the caller thinks they are subscribed to a stranger's trades
        and never will be, so the refusal must be a refusal and the relation must not
        be recorded.
        """
        store.failure = "write"
        r = client.post(FOLLOW.format(trader_id=TRADER), headers=_token())
        assert r.status_code == 503, (r.status_code, r.text[:200])
        assert "nothing was changed" in r.json()["detail"].lower(), r.json()
        assert store.follows == set()

    def test_unfollow_reports_what_it_removed(self, client, store):
        client.post(FOLLOW.format(trader_id=TRADER), headers=_token())
        r = client.delete(FOLLOW.format(trader_id=TRADER), headers=_token())
        assert r.status_code == 200, (r.status_code, r.text[:200])
        assert r.json()["removed"] is True
        assert store.follows == set()

    def test_unfollowing_someone_you_never_followed_is_not_an_error(self, client, store):
        """Idempotent by design; a 404 here would break every client's "unsubscribe".

        Pinned so a future "tightening" has to contradict an explicit assertion
        rather than a comment.
        """
        r = client.delete(FOLLOW.format(trader_id=TRADER), headers=_token())
        assert r.status_code == 200, (r.status_code, r.text[:200])
        assert r.json()["removed"] is False, "a no-op was reported as a removal"


class TestTheRosters:
    def _seed(self, store, n: int):
        for i in range(n):
            store.follows.add((f"fan-{i}", TRADER))
            store.since[(f"fan-{i}", TRADER)] = f"2026-11-{10 + i:02d}T00:00:00+00:00"

    def test_the_count_is_the_total_and_the_rows_are_the_page(self, client, store):
        self._seed(store, 5)
        r = client.get(FOLLOWERS.format(trader_id=TRADER) + "?limit=2")
        assert r.status_code == 200, r.text[:200]
        body = r.json()
        assert body["count"] == 5, "the roster reported the page size as the total"
        assert len(body["followers"]) == 2
        assert body["limit"] == 2 and body["offset"] == 0

    def test_pages_do_not_repeat_or_drop_a_follower(self, client, store):
        self._seed(store, 5)
        page1 = client.get(FOLLOWERS.format(trader_id=TRADER) + "?limit=2&offset=0").json()["followers"]
        page2 = client.get(FOLLOWERS.format(trader_id=TRADER) + "?limit=2&offset=2").json()["followers"]
        page3 = client.get(FOLLOWERS.format(trader_id=TRADER) + "?limit=2&offset=4").json()["followers"]
        ids = [e["trader_id"] for e in [*page1, *page2, *page3]]
        assert len(ids) == 5 and len(set(ids)) == 5, ids

    def test_entries_carry_a_username_and_a_date_not_an_id_alone(self, client, store):
        self._seed(store, 1)
        entry = client.get(FOLLOWERS.format(trader_id=TRADER)).json()["followers"][0]
        assert entry["username"], entry
        assert entry["since"], "a roster without dates cannot be shown as 'recent followers'"

    def test_the_two_directions_do_not_share_a_key(self, client, store):
        """`followers` and `following` come from one shared helper.

        If it ever returns the same key for both, the page shows your own follows as
        your audience; the assertion is that each response has its own list and not
        the other's.
        """
        store.follows.add(("follower-one", "trader-two"))
        store.since[("follower-one", "trader-two")] = "2026-11-01T00:00:00+00:00"
        following = client.get(FOLLOWING.format(trader_id="follower-one")).json()
        followers = client.get(FOLLOWERS.format(trader_id="trader-two")).json()
        assert [e["trader_id"] for e in following["following"]] == ["trader-two"]
        assert [e["trader_id"] for e in followers["followers"]] == ["follower-one"]
        assert "followers" not in following or following["followers"] != followers["followers"]

    def test_an_unreadable_relation_table_refuses_rather_than_listing_nobody(self, client, store):
        self._seed(store, 3)
        store.failure = "read"
        r = client.get(FOLLOWERS.format(trader_id=TRADER))
        assert r.status_code == 503, (r.status_code, r.text[:200])

    def test_an_empty_roster_is_200_with_an_empty_list(self, client, store):
        body = client.get(FOLLOWERS.format(trader_id=TRADER)).json()
        assert body["followers"] == [] and body["count"] == 0

    def test_an_unknown_trader_is_404_rather_than_an_empty_roster(self, client, store):
        """The distinction the whole file is about: no such trader vs a trader no one follows."""
        r = client.get(FOLLOWERS.format(trader_id="ghost"))
        assert r.status_code == 404, (r.status_code, r.text[:200])


class TestPublicSignalsAndStrategies:
    def test_private_feed_items_are_not_served_to_strangers(self, client, store):
        store.feed.update(
            {
                "s1": {"id": "s1", "trader_id": TRADER, "is_public": True, "created_at": "2026-11-18T10:00:00+00:00"},
                "s2": {"id": "s2", "trader_id": TRADER, "is_public": False, "created_at": "2026-11-18T11:00:00+00:00"},
                "s3": {
                    "id": "s3",
                    "trader_id": "trader-two",
                    "is_public": True,
                    "created_at": "2026-11-18T12:00:00+00:00",
                },
            }
        )
        body = client.get(SIGNALS.format(trader_id=TRADER)).json()
        assert [s["id"] for s in body["signals"]] == ["s1"], body
        assert body["total"] == 1, "the total counted a private or another trader's signal"

    def test_signals_are_newest_first(self, client, store):
        store.feed.update(
            {
                "old": {"id": "old", "trader_id": TRADER, "is_public": True, "created_at": "2026-11-01T00:00:00+00:00"},
                "new": {"id": "new", "trader_id": TRADER, "is_public": True, "created_at": "2026-11-18T00:00:00+00:00"},
            }
        )
        ids = [s["id"] for s in client.get(SIGNALS.format(trader_id=TRADER)).json()["signals"]]
        assert ids == ["new", "old"], ids

    def test_limit_is_clamped_instead_of_bouncing_or_dumping_the_store(self, client, store):
        store.feed.update(
            {
                f"s{i}": {
                    "id": f"s{i}",
                    "trader_id": TRADER,
                    "is_public": True,
                    "created_at": f"2026-11-{i:02d}T00:00:00+00:00",
                }
                for i in range(1, 4)
            }
        )
        r = client.get(SIGNALS.format(trader_id=TRADER) + "?limit=9999")
        assert r.status_code == 200, (r.status_code, r.text[:200])
        assert len(r.json()["signals"]) <= 100, "a caller can ask for the entire feed"
        r2 = client.get(SIGNALS.format(trader_id=TRADER) + "?limit=0")
        assert r2.status_code == 200, "a zero limit is a bad request to nobody; clamp it"
        assert len(r2.json()["signals"]) == 1

    def test_only_public_strategies_are_listed(self, client, store):
        store.strategies = [
            {"id": "pub", "name": "public one", "is_public": True},
            {"id": "priv", "name": "private two", "is_public": False},
            {"id": "unmarked", "name": "no flag"},
        ]
        body = client.get(STRATEGIES.format(trader_id=TRADER)).json()
        assert [s["id"] for s in body["strategies"]] == ["pub"], body
        assert body["total"] == 1

    def test_no_strategies_is_an_empty_list_not_a_404(self, client, store):
        store.strategies = []
        body = client.get(STRATEGIES.format(trader_id="trader-two")).json()
        assert body == {"strategies": [], "total": 0}


class TestStatsAndExistence:
    def test_an_unknown_trader_gets_no_fabricated_track_record(self, client, store):
        r = client.get(STATS.format(trader_id="ghost"))
        assert r.status_code == 404, (
            f"a request for a trader that does not exist answered {r.status_code} with {r.text[:120]}"
        )

    def test_unmeasured_statistics_are_null_and_say_so(self, client, store):
        """`{"win_rate": 0.0}` is a claim; `null` with `measured: false` is an admission.

        The route used to answer the first for anyone it could not find.
        """
        store.memory_stats = None
        body = client.get(STATS.format(trader_id=TRADER)).json()
        assert body["measured"] is False, body
        for key in ("total_trades", "win_rate", "total_pnl", "sharpe_ratio"):
            assert body[key] is None, f"{key} was invented: {body[key]!r}"
        # Derived figures the route has no source for are absent too, not zero.
        assert body["total_return_pct"] is None
        assert body["max_drawdown_pct"] is None

    def test_a_measured_trader_reports_the_numbers_it_has(self, client, store):
        store.memory_stats = {"total_trades": 42, "win_rate": 0.62, "total_pnl": 120.5, "sharpe_ratio": 1.4}
        body = client.get(STATS.format(trader_id=TRADER)).json()
        assert body["measured"] is True
        assert body["total_trades"] == 42
        assert body["win_rate"] == pytest.approx(0.62)
        assert body["sharpe_ratio"] == pytest.approx(1.4)

    def test_a_count_of_followers_survives_a_stats_read(self, client, store):
        """The stats page is the one a copier reads before allocating; its follower
        count comes from the same relation store as the roster, so the two must not
        disagree about whether a failure is a zero."""
        store.follows.add(("trader-two", TRADER))
        body = client.get(STATS.format(trader_id=TRADER)).json()
        assert body["followers"] == 1
        store.failure = "read"
        refused = client.get(STATS.format(trader_id=TRADER))
        assert refused.status_code in (200, 503), refused.status_code
        if refused.status_code == 200:
            assert refused.json()["followers"] is None, "an unreadable relation table was reported as zero followers"
