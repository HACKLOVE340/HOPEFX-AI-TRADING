"""An expired paper-account lease must not overwrite a newer worker's book."""

from types import SimpleNamespace

import pytest
from redis.exceptions import WatchError

from execution.redis_state import RedisStateStore

pytestmark = pytest.mark.unit


class _Pipeline:
    def __init__(self, redis):
        self.redis = redis
        self.commands = []
        self.version = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def watch(self, key):
        assert key == self.redis.lock_key
        self.version = self.redis.version

    def get(self, key):
        return self.redis.values.get(key)

    def smembers(self, key):
        return set()

    def multi(self):
        pass

    def __getattr__(self, name):
        if name not in {"set", "delete", "sadd", "hset", "rpush"}:
            raise AttributeError(name)

        def enqueue(*args, **kwargs):
            self.commands.append((name, args, kwargs))

        return enqueue

    def execute(self):
        if self.redis.expire_before_execute:
            self.redis.values[self.redis.lock_key] = b"successor"
            self.redis.version += 1
        if self.version is not None and self.redis.version != self.version:
            raise WatchError("lease changed")
        for name, args, _ in self.commands:
            if name == "set":
                self.redis.values[args[0]] = args[1]
            elif name == "delete":
                self.redis.values.pop(args[0], None)


class _Redis:
    def __init__(self):
        self.values = {}
        self.version = 0
        self.expire_before_execute = False
        self.lock_key = None

    def lock(self, key, **kwargs):
        self.lock_key = key
        redis = self

        class Lock:
            local = SimpleNamespace(token=b"original")

            def acquire(self):
                redis.values[key] = self.local.token
                redis.version += 1
                return True

            def release(self):
                if redis.values.get(key) == self.local.token:
                    redis.values.pop(key)
                    redis.version += 1

        return Lock()

    def get(self, key):
        return self.values.get(key)

    def smembers(self, key):
        return set()

    def pipeline(self, transaction=True):
        return _Pipeline(self)


def _save(store):
    store.save_account_snapshot(
        balance=12000, orders=[], positions=[], trades=[], equity_history=[]
    )


def test_expired_lease_cannot_commit_a_paper_account_snapshot():
    redis = _Redis()
    store = RedisStateStore(redis, namespace="lease-loss", state_ttl=None)
    redis.expire_before_execute = True

    with store.account_lock():
        with pytest.raises((TimeoutError, WatchError)):
            _save(store)

    assert store._balance_key not in redis.values
    assert redis.values[store._account_lock_key] == b"successor"


def test_snapshot_requires_the_account_lease():
    redis = _Redis()
    store = RedisStateStore(redis, namespace="no-lease", state_ttl=None)

    with pytest.raises((RuntimeError, TimeoutError)):
        _save(store)
    assert store._balance_key not in redis.values


def test_successor_lock_token_refuses_snapshot_before_multi():
    redis = _Redis()
    store = RedisStateStore(redis, namespace="new-owner", state_ttl=None)

    with store.account_lock():
        redis.values[store._account_lock_key] = b"successor"
        redis.version += 1
        with pytest.raises(TimeoutError, match="lease was lost"):
            _save(store)

    assert store._balance_key not in redis.values


def test_valid_lease_commits_the_account_snapshot():
    redis = _Redis()
    store = RedisStateStore(redis, namespace="valid-lease", state_ttl=None)

    with store.account_lock():
        _save(store)

    assert store.load_balance() == 12000
