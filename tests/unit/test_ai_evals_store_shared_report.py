"""The eval report store: Redis round-trip, decode failures, and build_from_env.

``ai/evals/store.py`` keeps the promotion gate's evidence outside the process,
so a restart does not erase it. These tests pin the three ways that can go
wrong: a store that is absent, a store that cannot be reached at startup, and
a stored value that is not a report.
"""

from __future__ import annotations

import json

import pytest

from ai.evals import store as evals_store
from ai.evals.suite import SuiteReport


#: A fake password for URL-shape tests. Not a credential.
_PW = "s3cret"  # pragma: allowlist secret


class _FakeRedis:
    def __init__(self, value=None, ping_error: Exception | None = None) -> None:
        self.value = value
        self.sets: list[tuple] = []
        self.ping_error = ping_error

    def set(self, key, payload, ex=None):
        self.sets.append((key, payload, ex))
        self.value = payload

    def get(self, key):
        return self.value

    def ping(self):
        if self.ping_error is not None:
            raise self.ping_error
        return True


@pytest.fixture(autouse=True)
def _no_installed_store():
    evals_store.set_store(None)
    yield
    evals_store.set_store(None)


def _report() -> SuiteReport:
    return SuiteReport(score=0.75, total=4, passed=3, failed_case_ids=("c4",), ran_at=1700000000.0)


def test_redis_store_round_trips_a_report() -> None:
    client = _FakeRedis()
    shared = evals_store.RedisEvalReportStore(client)
    shared.save_report(evals_store._encode(_report()))
    assert client.sets[0][0] == evals_store.REPORT_KEY
    assert client.sets[0][2] == evals_store.REPORT_TTL_S
    loaded = evals_store._decode(shared.load_report())
    assert loaded == _report()


def test_load_report_returns_none_when_nothing_is_stored() -> None:
    assert evals_store.RedisEvalReportStore(_FakeRedis(None)).load_report() is None


def test_load_report_decodes_bytes_and_str() -> None:
    assert evals_store.RedisEvalReportStore(_FakeRedis(b"abc")).load_report() == "abc"
    assert evals_store.RedisEvalReportStore(_FakeRedis("abc")).load_report() == "abc"


def test_save_and_load_go_through_the_installed_store() -> None:
    client = _FakeRedis()
    evals_store.set_store(evals_store.RedisEvalReportStore(client))
    assert evals_store.store_is_shared() is True
    assert evals_store.save(_report()) is True
    loaded = evals_store.load()
    assert loaded is not None
    assert loaded.score == 0.75 and loaded.failed_case_ids == ("c4",)


def test_without_a_store_nothing_is_shared_and_nothing_is_saved() -> None:
    assert evals_store.store_is_shared() is False
    assert evals_store.save(_report()) is False
    assert evals_store.load() is None


def test_save_reports_failure_without_raising() -> None:
    class _Broken:
        def save_report(self, payload: str) -> None:
            raise OSError("connection reset")

    evals_store.set_store(_Broken())
    assert evals_store.save(_report()) is False


def test_load_returns_none_when_the_store_raises() -> None:
    class _Broken:
        def load_report(self):
            raise OSError("connection reset")

    evals_store.set_store(_Broken())
    assert evals_store.load() is None


def test_load_returns_none_for_an_empty_payload() -> None:
    class _Empty:
        def load_report(self):
            return ""

    evals_store.set_store(_Empty())
    assert evals_store.load() is None


@pytest.mark.parametrize(
    "payload",
    [
        "not json",
        json.dumps({"score": 1.0}),  # missing keys
        json.dumps([1, 2, 3]),  # wrong shape
    ],
)
def test_decode_returns_none_for_a_value_that_is_not_a_report(payload: str) -> None:
    assert evals_store._decode(payload) is None


def test_decode_tolerates_a_missing_failed_case_list() -> None:
    payload = json.dumps({"score": 0.5, "total": 2, "passed": 1, "ran_at": 1.0})
    report = evals_store._decode(payload)
    assert report is not None and report.failed_case_ids == ()


def test_build_from_env_is_none_without_a_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REDIS_URL", raising=False)
    assert evals_store.build_from_env() is None
    monkeypatch.setenv("REDIS_URL", "   ")
    assert evals_store.build_from_env() is None


def test_build_from_env_returns_a_store_when_redis_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    import redis

    seen: dict = {}
    client = _FakeRedis()

    def _from_url(url, **kwargs):
        seen["url"] = url
        seen["kwargs"] = kwargs
        return client

    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("REDIS_PASSWORD", _PW)
    monkeypatch.setattr(redis.Redis, "from_url", staticmethod(_from_url))
    built = evals_store.build_from_env()
    assert isinstance(built, evals_store.RedisEvalReportStore)
    assert _PW + "@" in seen["url"]
    assert seen["kwargs"]["socket_timeout"] == 2.0


def test_build_from_env_declines_when_redis_does_not_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    import redis

    client = _FakeRedis(ping_error=ConnectionError("refused"))
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.delenv("REDIS_PASSWORD", raising=False)
    monkeypatch.setattr(redis.Redis, "from_url", staticmethod(lambda url, **kw: client))
    assert evals_store.build_from_env() is None
