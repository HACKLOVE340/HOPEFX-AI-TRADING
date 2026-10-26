"""security/global_fortress.py: the brain's response decisions and the fix approval gate.

The brain turns an intent into a severity, a severity into an action (RL agent when
available, thresholds otherwise), and an action into Redis state. A nuclear action sets
a lockdown and can trigger an ArgoCD rollback. The fix routes decide whether an
LLM-drafted code change becomes a GitHub PR. The tests pin:

- the intent-to-severity table, and that an unrecognised LLM answer becomes "unknown",
- the rule-based thresholds, and that the RL observation carries the lockdown flag,
- each action writes exactly the Redis state it promises; the nuclear action locks down,
- lockdown sets the flag, blocks the IP, and treats a failed ArgoCD webhook as non-fatal,
- approve_fix removes the record from the queue, publishes it, and records the PR;
  a missing pending fix is a 404; decline archives the record without publishing,
- the admin router refuses anonymous callers.

Redis, the RL agent, the LLM, the PR publisher and httpx are replaced by fakes.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import security.global_fortress as gf


class _FakeRedis:
    def __init__(self):
        self.lists: dict[str, list] = {}
        self.hashes: dict[str, dict] = {}
        self.kv: dict[str, str] = {}
        self.ttl: dict[str, int] = {}

    async def lrange(self, key, start, stop):
        return list(self.lists.get(key, []))[start : stop + 1]

    async def lrem(self, key, count, value):
        items = self.lists.get(key, [])
        if value in items:
            items.remove(value)
        return 1

    async def rpush(self, key, *values):
        self.lists.setdefault(key, []).extend(values)
        return len(self.lists[key])

    async def ltrim(self, key, start, stop):
        items = self.lists.get(key, [])
        self.lists[key] = items[start:] if start < 0 else items[start : stop + 1]
        return True

    async def hset(self, key, field, value):
        self.hashes.setdefault(key, {})[field] = value
        return 1

    async def set(self, key, value, ex=None):
        self.kv[key] = value
        self.ttl[key] = ex
        return True

    async def setex(self, key, ttl, value):
        self.kv[key] = value
        self.ttl[key] = ttl
        return True


@pytest.fixture
def redis(monkeypatch):
    fake = _FakeRedis()

    async def fake_get_redis():
        return fake

    monkeypatch.setattr(gf, "_get_redis", fake_get_redis)
    monkeypatch.setattr(gf, "_get_rl_agent", lambda: None)
    monkeypatch.setattr(gf, "ARGOCD_WEBHOOK", "")
    return fake


@pytest.fixture
def brain():
    return gf.HOPEFXBrain(FastAPI())


# ── Intent and severity ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("intent", "score"),
    [("probe", 0.2), ("bruteforce", 0.5), ("unknown", 0.3), ("exfil", 0.8), ("ddos", 0.9), ("nonsense", 0.3)],
)
def test_each_intent_maps_to_its_severity(intent, score):
    assert gf.HOPEFXBrain._severity_from_intent(intent) == score


def test_an_llm_answer_outside_the_vocabulary_becomes_unknown(monkeypatch, brain):
    async def answer(prompt):
        return "EXFILTRATION of everything"

    monkeypatch.setattr("security.llm_wrapper.call_llm", answer)
    assert asyncio.run(brain._llm_intent("GET /etc/passwd")) == "unknown"


def test_a_known_llm_intent_is_taken_from_the_first_word(monkeypatch, brain):
    async def answer(prompt):
        return "  Exfil  because the body is large"

    monkeypatch.setattr("security.llm_wrapper.call_llm", answer)
    assert asyncio.run(brain._llm_intent("POST /upload")) == "exfil"


def test_an_llm_failure_is_unknown_not_an_error(monkeypatch, brain):
    async def boom(prompt):
        raise RuntimeError("no vendor")

    monkeypatch.setattr("security.llm_wrapper.call_llm", boom)
    assert asyncio.run(brain._llm_intent("x")) == "unknown"


def test_the_llm_prompt_receives_at_most_512_characters_of_the_log(monkeypatch, brain):
    seen = {}

    async def capture(prompt):
        seen["prompt"] = prompt
        return "probe"

    monkeypatch.setattr("security.llm_wrapper.call_llm", capture)
    asyncio.run(brain._llm_intent("A" * 5000))
    assert "A" * 512 in seen["prompt"]
    assert "A" * 513 not in seen["prompt"]


# ── Action choice ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("severity", "action"),
    [(0.1, gf.ACTION_MONITOR), (0.3, gf.ACTION_RATE_LIMIT), (0.5, gf.ACTION_BLOCK), (0.8, gf.ACTION_NUCLEAR)],
)
def test_without_the_rl_agent_thresholds_pick_the_action(brain, severity, action):
    assert brain._rl_decide(severity, {}) == action


def test_the_rl_agent_receives_normalised_position_and_lockdown_state(monkeypatch, brain):
    seen = {}

    class _Agent:
        def predict(self, obs, deterministic):
            seen["obs"] = obs
            seen["deterministic"] = deterministic
            return 2, None

    monkeypatch.setattr(gf, "_get_rl_agent", lambda: _Agent())
    brain._lockdown_active = True
    assert brain._rl_decide(0.5, {"lat": 45.0, "lon": -90.0}) == 2
    assert seen["deterministic"] is True
    assert list(seen["obs"]) == pytest.approx([0.5, 1.0, 0.5, -0.5, 0.0, 0.0])


def test_a_failing_rl_agent_falls_back_to_thresholds(monkeypatch, brain):
    class _Broken:
        def predict(self, obs, deterministic):
            raise RuntimeError("model corrupt")

    monkeypatch.setattr(gf, "_get_rl_agent", lambda: _Broken())
    assert brain._rl_decide(0.9, {}) == gf.ACTION_NUCLEAR


# ── Executing an action ───────────────────────────────────────────────────


def test_monitor_only_records_the_decision(redis, brain):
    asyncio.run(brain._execute_action(gf.ACTION_MONITOR, "203.0.113.5"))
    record = json.loads(redis.hashes["brain:actions"]["203.0.113.5"])
    assert record["action"] == "monitor"
    assert "ratelimit:block:203.0.113.5" not in redis.kv
    assert "ip:blocked:203.0.113.5" not in redis.kv


def test_rate_limit_sets_a_five_minute_limit(redis, brain):
    asyncio.run(brain._execute_action(gf.ACTION_RATE_LIMIT, "203.0.113.5"))
    assert redis.kv["ratelimit:block:203.0.113.5"] == "1"
    assert redis.ttl["ratelimit:block:203.0.113.5"] == 300


def test_block_sets_a_one_hour_block_and_lists_the_ip(redis, brain):
    asyncio.run(brain._execute_action(gf.ACTION_BLOCK, "203.0.113.5"))
    assert redis.ttl["ip:blocked:203.0.113.5"] == 3600
    assert redis.lists["security:blocked_ips"] == ["203.0.113.5"]
    assert "lockdown:active" not in redis.kv


def test_nuclear_triggers_a_full_lockdown(redis, brain):
    asyncio.run(brain._execute_action(gf.ACTION_NUCLEAR, "203.0.113.5"))
    assert brain._lockdown_active is True
    assert redis.kv["lockdown:active"] == "true"


def test_without_redis_an_action_is_a_no_op_and_does_not_raise(monkeypatch, brain):
    async def no_redis():
        return None

    monkeypatch.setattr(gf, "_get_redis", no_redis)
    asyncio.run(brain._execute_action(gf.ACTION_BLOCK, "203.0.113.5"))


# ── Lockdown ──────────────────────────────────────────────────────────────


def test_lockdown_sets_the_flag_blocks_the_ip_and_writes_a_critical_alert(redis, brain):
    asyncio.run(brain.trigger_full_lockdown("198.51.100.9"))
    assert brain._lockdown_active is True
    assert redis.ttl["lockdown:active"] == 3600
    assert redis.ttl["ip:blocked:198.51.100.9"] == 86400
    alert = json.loads(redis.lists["alerts:critical"][0])
    assert alert["type"] == "lockdown" and alert["ip"] == "198.51.100.9"


def test_lockdown_posts_an_argocd_rollback_when_configured(monkeypatch, redis, brain):
    posted = []

    class _Client:
        def __init__(self, timeout):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, json):
            posted.append((url, json))

    monkeypatch.setattr(gf, "ARGOCD_WEBHOOK", "https://argocd.example/hook")
    monkeypatch.setattr(gf.httpx, "AsyncClient", _Client)
    asyncio.run(brain.trigger_full_lockdown("198.51.100.9"))
    assert posted == [
        ("https://argocd.example/hook", {"action": "rollback", "reason": "nuclear_lockdown:198.51.100.9"})
    ]


def test_a_failing_argocd_webhook_does_not_undo_the_lockdown(monkeypatch, redis, brain):
    class _Down:
        def __init__(self, timeout):
            pass

        async def __aenter__(self):
            raise ConnectionError("argocd unreachable")

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(gf, "ARGOCD_WEBHOOK", "https://argocd.example/hook")
    monkeypatch.setattr(gf.httpx, "AsyncClient", _Down)
    asyncio.run(brain.trigger_full_lockdown("198.51.100.9"))
    assert brain._lockdown_active is True
    assert redis.kv["lockdown:active"] == "true"


# ── Fix approval gate (HTTP) ──────────────────────────────────────────────


class _FakePublisher:
    def __init__(self, result=None, error=None):
        self.result = result or {
            "status": "created",
            "pr_url": "https://github.example/pr/7",
            "pr_number": 7,
            "branch": "auto-heal/x",
        }
        self.error = error
        self.calls = []

    async def publish(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.result


def _client(brain, redis):
    app = FastAPI()
    app.include_router(gf._build_router(brain))
    return TestClient(app)


def _queue_fix(redis, endpoint="/api/orders", status="pending"):
    rec = {"endpoint": endpoint, "status": status, "original": "old()", "fix": "new()", "ts": "2026-10-25T00:00:00Z"}
    redis.lists.setdefault("fixes:queue", []).append(json.dumps(rec))
    return rec


def _admit(client):
    """Let the router's admin dependency through, as an authorised operator would."""
    from api.auth import require_role

    client.app.dependency_overrides[require_role("admin")] = lambda: None
    return client


def test_approving_a_pending_fix_publishes_it_and_records_the_pr(monkeypatch, redis, brain):
    publisher = _FakePublisher()
    monkeypatch.setattr("security.github_pr_publisher.get_pr_publisher", lambda: publisher)
    rec = _queue_fix(redis)
    client = _admit(_client(brain, redis))
    r = client.post("/api/security/fixes/approve", json={"endpoint": "/api/orders", "approved_by": "alice"})

    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "approved"
    assert body["pr_url"] == "https://github.example/pr/7"
    assert body["pr_number"] == 7
    assert publisher.calls[0]["approved_by"] == "alice"
    assert publisher.calls[0]["fix_code"] == rec["fix"]
    assert redis.lists["fixes:queue"] == []
    approved = json.loads(redis.lists["fixes:approved"][0])
    assert approved["status"] == "approved" and approved["approved_by"] == "alice"


def test_approving_a_fix_that_is_not_pending_is_a_404(monkeypatch, redis, brain):
    publisher = _FakePublisher()
    monkeypatch.setattr("security.github_pr_publisher.get_pr_publisher", lambda: publisher)
    _queue_fix(redis, status="declined")
    client = _admit(_client(brain, redis))
    r = client.post("/api/security/fixes/approve", json={"endpoint": "/api/orders"})
    assert r.status_code == 404
    assert publisher.calls == []


def test_a_failed_pr_publish_is_reported_not_hidden(monkeypatch, redis, brain):
    publisher = _FakePublisher(error=RuntimeError("github 500 with internal detail"))
    monkeypatch.setattr("security.github_pr_publisher.get_pr_publisher", lambda: publisher)
    _queue_fix(redis)
    client = _admit(_client(brain, redis))
    r = client.post("/api/security/fixes/approve", json={"endpoint": "/api/orders"})
    body = r.json()
    assert body["pr_status"] == "error"
    assert body["pr_error"] == "PR publish failed — check server logs"
    assert "internal detail" not in r.text


def test_declining_archives_the_fix_without_publishing(monkeypatch, redis, brain):
    publisher = _FakePublisher()
    monkeypatch.setattr("security.github_pr_publisher.get_pr_publisher", lambda: publisher)
    _queue_fix(redis)
    client = _admit(_client(brain, redis))
    r = client.post("/api/security/fixes/decline", json={"endpoint": "/api/orders", "declined_by": "bob"})
    assert r.json() == {"status": "declined", "endpoint": "/api/orders"}
    assert publisher.calls == []
    assert redis.lists["fixes:queue"] == []
    declined = json.loads(redis.lists["fixes:declined"][0])
    assert declined["status"] == "declined" and declined["declined_by"] == "bob"


def test_the_security_router_refuses_an_anonymous_caller(redis, brain):
    client = _client(brain, redis)
    r = client.post("/api/security/fixes/approve", json={"endpoint": "/api/orders"})
    assert r.status_code in (401, 403)
    assert redis.lists.get("fixes:queue") is None
