# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A Redis-backed spend counter, shared across workers and across restarts.

`ai/gateway/budget.py` held the month's spend in a module global. That broke
the ceiling in two ways, one live and one waiting:

* Every restart reset the month to $0. A deployment that restarts daily had no
  effective monthly cap at all.
* `API_WORKERS` defaults to 1, but at any higher value each worker process kept
  its own `_spend` dict. Four workers meant four full allowances — the number in
  the settings form silently stopped meaning what it said.

**Synchronous by design.** The gateway is synchronous and its callers already
wrap it in `asyncio.to_thread` (`api/brain.py:663`, `security/llm_wrapper.py:92`),
so this runs on a worker thread where a blocking client is the correct choice.
Reaching for the async client here would mean driving a loop from inside a
thread that is itself standing in for one.

**Atomicity matters more than it looks.** A single Redis script checks current
spend, outstanding holds and rolling call velocity, then records a reservation.
The vendor is contacted only after that script accepts. A second script settles
the hold and the actual bill exactly once, even when requests overlap.
"""

from __future__ import annotations

import logging
import math
import os
import time
import uuid
from typing import Any
from redis_url import redis_url_with_password

logger = logging.getLogger(__name__)

#: One key per calendar month, so the period rolls by expiry rather than by a
#: process remembering to clear anything.
_SPEND_KEY = "hopefx:ai:budget:spend:{period}"
_EVENTS_KEY = "hopefx:ai:budget:events"

#: Spend keys outlive their month by a margin, so a report run on the 1st can
#: still read December. 70 days covers two full months plus slack.
_SPEND_TTL_S = 70 * 24 * 3600

#: The velocity window is an hour; keep a little more so an in-flight read
#: cannot race the trim.
_EVENTS_TTL_S = 2 * 3600

#: `timestamp|operator|cost`. A member that does not split into exactly this
#: many parts was written by something else and is skipped rather than guessed at.
_EVENT_FIELDS = 3
_HOLDS_KEY = "hopefx:ai:budget:holds:{period}"
_RESERVATION_KEY = "hopefx:ai:budget:reservation:{period}:{token}"

# Both the monthly and rolling limits are checked in one Redis operation.
# The reservation is visible to all workers before the caller can dispatch.
# Pending holds survive a crashed worker; this deliberately favours refusing
# subsequent calls over forgetting an unknown vendor bill.
_RESERVE_SCRIPT = """
local spend, holds, events, tokenkey = KEYS[1], KEYS[2], KEYS[3], KEYS[4]
local who, estimate = ARGV[1], tonumber(ARGV[2])
local operator_cap, global_cap = tonumber(ARGV[3]), tonumber(ARGV[4])
local operator_velocity, global_velocity = tonumber(ARGV[5]), tonumber(ARGV[6])
local calls_cap, window, token = tonumber(ARGV[7]), tonumber(ARGV[8]), ARGV[9]
local now = tonumber(redis.call('TIME')[1])
local operator_total = tonumber(redis.call('HGET', spend, who) or 0) + tonumber(redis.call('HGET', holds, who) or 0)
if operator_total + estimate > operator_cap or operator_cap <= 0 then return {0, 'operator budget exhausted'} end
local total = 0
for _, v in ipairs(redis.call('HVALS', spend)) do total = total + tonumber(v) end
for _, v in ipairs(redis.call('HVALS', holds)) do total = total + tonumber(v) end
if total + estimate > global_cap or global_cap <= 0 then return {0, 'global budget exhausted'} end
local operator_recent, global_recent, operator_calls = 0, 0, 0
for _, member in ipairs(redis.call('ZRANGEBYSCORE', events, now-window, '+inf')) do
  local name, cost = string.match(member, '^[^|]*|([^|]*)|([^|]*)|?')
  if name and cost then
    local amount = tonumber(cost) or 0
    global_recent = global_recent + amount
    if name == who then operator_recent = operator_recent + amount; operator_calls = operator_calls + 1 end
  end
end
if operator_calls >= calls_cap then return {0, 'call rate exceeded'} end
if operator_recent + estimate > operator_velocity then return {0, 'spend velocity exceeded'} end
if global_recent + estimate > global_velocity then return {0, 'global spend velocity exceeded'} end
local member = tostring(now) .. '|' .. who .. '|' .. tostring(estimate) .. '|' .. token
redis.call('HINCRBYFLOAT', holds, who, estimate)
redis.call('HSET', tokenkey, 'state', 'pending', 'operator', who, 'amount', estimate, 'event', member, 'time', now)
redis.call('ZADD', events, now, member)
redis.call('EXPIRE', spend, 6048000)
redis.call('EXPIRE', holds, 6048000)
redis.call('EXPIRE', tokenkey, 6048000)
redis.call('EXPIRE', events, 7200)
return {1, token}
"""

_SETTLE_SCRIPT = """
local spend, holds, events, tokenkey = KEYS[1], KEYS[2], KEYS[3], KEYS[4]
local who, actual, token = ARGV[1], tonumber(ARGV[2]), ARGV[3]
local state = redis.call('HGET', tokenkey, 'state')
if state == 'settled' then return 0 end
if state ~= 'pending' or redis.call('HGET', tokenkey, 'operator') ~= who then return redis.error_reply('unknown budget reservation') end
local estimate = tonumber(redis.call('HGET', tokenkey, 'amount'))
local member = redis.call('HGET', tokenkey, 'event')
local at = tonumber(redis.call('HGET', tokenkey, 'time'))
redis.call('HINCRBYFLOAT', holds, who, -estimate)
redis.call('HINCRBYFLOAT', spend, who, actual)
redis.call('ZREM', events, member)
redis.call('ZADD', events, at, tostring(at) .. '|' .. who .. '|' .. tostring(actual) .. '|' .. token)
redis.call('HSET', tokenkey, 'state', 'settled')
redis.call('EXPIRE', spend, 6048000)
redis.call('EXPIRE', holds, 6048000)
redis.call('EXPIRE', events, 7200)
return 1
"""


class RedisBudgetStore:
    """`BudgetStore` over a synchronous Redis client.

    Constructed with an already-connected client rather than building one, so
    the TLS enforcement and password injection in `cache/redis_client.py` stay
    the single place that knows how to reach Redis safely.
    """

    #: Durable AND shared: this is what makes `store_is_shared()` answer True.
    shared = True

    def __init__(self, client: Any) -> None:
        self._r = client

    # -- monthly spend ---------------------------------------------------------

    def get_spend(self, period: str) -> dict[str, float]:
        raw = self._r.hgetall(_SPEND_KEY.format(period=period)) or {}
        out: dict[str, float] = {}
        for key, value in raw.items():
            operator = key.decode() if isinstance(key, bytes) else str(key)
            try:
                out[operator] = float(value)
            except (TypeError, ValueError):
                # A non-numeric value means something else wrote to our key.
                # Skipping it under-reports, so it is reported rather than
                # silently dropped.
                logger.error("ai.gateway.budget: non-numeric spend for %r in %s", operator, period)
        return out

    def add_spend(self, period: str, operator: str, cost: float) -> None:
        key = _SPEND_KEY.format(period=period)
        pipe = self._r.pipeline()
        pipe.hincrbyfloat(key, operator, float(cost))
        pipe.expire(key, _SPEND_TTL_S)
        pipe.execute()

    def reserve(
        self,
        period: str,
        operator: str,
        amount: float,
        operator_cap: float,
        global_cap: float,
        operator_velocity: float,
        global_velocity: float,
        calls_cap: int,
        window_s: float,
    ) -> tuple[bool, str]:
        """Reserve monthly, hourly and call headroom atomically across workers."""
        if (
            not operator
            or "|" in operator
            or any(
                not math.isfinite(value)
                for value in (amount, operator_cap, global_cap, operator_velocity, global_velocity, window_s)
            )
        ):
            raise ValueError("invalid budget reservation parameters")
        token = uuid.uuid4().hex
        result = self._r.eval(
            _RESERVE_SCRIPT,
            4,
            _SPEND_KEY.format(period=period),
            _HOLDS_KEY.format(period=period),
            _EVENTS_KEY,
            _RESERVATION_KEY.format(period=period, token=token),
            operator,
            amount,
            operator_cap,
            global_cap,
            operator_velocity,
            global_velocity,
            calls_cap,
            window_s,
            token,
        )
        accepted = int(result[0]) == 1
        response = result[1].decode() if isinstance(result[1], bytes) else str(result[1])
        return accepted, response

    def settle(self, period: str, token: str, operator: str, actual: float) -> None:
        if not math.isfinite(actual) or actual < 0:
            raise ValueError("invalid billed usage")
        self._r.eval(
            _SETTLE_SCRIPT,
            4,
            _SPEND_KEY.format(period=period),
            _HOLDS_KEY.format(period=period),
            _EVENTS_KEY,
            _RESERVATION_KEY.format(period=period, token=token),
            operator,
            actual,
            token,
        )

    # -- velocity window -------------------------------------------------------

    def record_event(self, ts: float, operator: str, cost: float) -> None:
        """Append one call to the rolling window.

        Scored by wall clock, not by the caller's `time.monotonic()`: monotonic
        clocks are per-process and not comparable between workers, so a shared
        window has to agree on an absolute scale. `window_events` converts back
        to the caller's monotonic frame.

        `ts` is CONVERTED, not ignored. An earlier draft computed its own
        `time.time()` and discarded the argument, which happened to be right in
        production — `charge()` always passes the current instant — and was
        wrong for any other caller, silently filing a backdated event as though
        it had just happened. A parameter a function accepts and does not use is
        a trap for whoever passes it next.
        """
        offset = time.time() - time.monotonic()
        at = ts + offset
        member = f"{at:.6f}|{operator}|{cost:.6f}"
        pipe = self._r.pipeline()
        pipe.zadd(_EVENTS_KEY, {member: at})
        pipe.zremrangebyscore(_EVENTS_KEY, 0, time.time() - _EVENTS_TTL_S)
        pipe.expire(_EVENTS_KEY, _EVENTS_TTL_S)
        pipe.execute()

    def window_events(self, since_ts: float) -> list[tuple[float, str, float]]:
        """Events since `since_ts`, expressed in the caller's monotonic frame.

        `since_ts` arrives as a monotonic value. The offset between the two
        clocks is computed per call rather than cached, because a cached offset
        drifts and a drifting window silently changes how long an hour is.
        """
        offset = time.time() - time.monotonic()
        raw = self._r.zrangebyscore(_EVENTS_KEY, since_ts + offset, "+inf") or []
        out: list[tuple[float, str, float]] = []
        for member in raw:
            text = member.decode() if isinstance(member, bytes) else str(member)
            parts = text.split("|")
            if len(parts) not in (_EVENT_FIELDS, 4):
                continue
            try:
                out.append((float(parts[0]) - offset, parts[1], float(parts[2])))
            except ValueError:
                continue
        return out


def build_from_env() -> RedisBudgetStore | None:
    """A store from this deployment's Redis, or None when there is none.

    None is a legitimate answer — a single-worker dev box with no Redis runs on
    the in-memory counter exactly as before. The caller reports which of the two
    happened; it does not treat None as an error.
    """
    url = (os.getenv("REDIS_URL") or "").strip()
    if not url:
        return None
    try:
        from redis.client import Redis

        from cache.redis_client import _enforce_tls, inject_redis_password

        url = _enforce_tls(url)
        url = inject_redis_password(url, os.getenv("REDIS_PASSWORD"))
        client = Redis.from_url(redis_url_with_password(url), socket_timeout=2.0, socket_connect_timeout=2.0)
        # Proving it answers here rather than on the first charge: a store that
        # cannot be reached should decline to install, not install and then fail
        # loudly on every model call for the life of the process.
        client.ping()
        return RedisBudgetStore(client)
    except Exception as exc:
        logger.error(
            "ai.gateway.budget: could not build the shared Redis counter (%s); "
            "deployed paid calls will be refused until this is resolved",
            exc,
        )
        return None


__all__ = ["RedisBudgetStore", "build_from_env"]
