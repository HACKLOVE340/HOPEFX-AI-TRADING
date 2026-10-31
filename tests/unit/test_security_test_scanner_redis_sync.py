"""The synchronous test scanner must use the synchronous Redis client API."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cache import redis_client
from security import test_scanner


class _FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.lists: dict[str, list[str]] = {}

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def set(self, key: str, value: str, ex: int | None = None) -> bool:
        del ex
        self.values[key] = value
        return True

    def rpush(self, key: str, value: str) -> int:
        self.lists.setdefault(key, []).append(value)
        return len(self.lists[key])

    def ltrim(self, key: str, start: int, end: int) -> bool:
        values = self.lists.get(key, [])
        resolved_start = max(0, len(values) + start) if start < 0 else start
        resolved_end = len(values) + end if end < 0 else end
        self.lists[key] = values[resolved_start : resolved_end + 1]
        return True

    def lrange(self, key: str, start: int, end: int) -> list[str]:
        values = self.lists.get(key, [])
        resolved_start = max(0, len(values) + start) if start < 0 else start
        resolved_end = len(values) + end if end < 0 else end
        return values[resolved_start : resolved_end + 1]


def test_scanner_uses_sync_redis_factory_for_index_and_run_stats(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_redis = _FakeRedis()
    monkeypatch.setattr(redis_client, "get_sync_redis_client", lambda: fake_redis)
    monkeypatch.setattr(test_scanner, "_INDEX_PATH", tmp_path / "test_index.json")

    fake_redis.values[test_scanner._REDIS_KEY] = json.dumps({"cached": True})
    assert test_scanner.get_test_index() == {"cached": True}

    fake_redis.values[test_scanner._REDIS_KEY] = json.dumps(["not", "an", "index"])
    monkeypatch.setattr(test_scanner, "_load_cached_index", lambda: {"from_disk": True})
    assert test_scanner.get_test_index() == {"from_disk": True}

    test_scanner._save_index({"saved": True})
    assert json.loads(fake_redis.values[test_scanner._REDIS_KEY]) == {"saved": True}
    assert json.loads((tmp_path / "test_index.json").read_text()) == {"saved": True}

    fake_redis.values["heal:last_test_run"] = json.dumps({"ts": "now", "passed": 4, "failed": 1})
    enriched = test_scanner._enrich_with_run_stats({"cached": True})
    assert enriched["last_run"] == "now"
    assert enriched["last_run_passed"] == 4
    assert enriched["last_run_failed"] == 1

    test_scanner.record_test_run(passed=3, failed=0)
    assert json.loads(fake_redis.values["heal:last_test_run"])["passed"] == 3
    history = test_scanner.get_test_run_history()
    assert history[0]["passed"] == 3
