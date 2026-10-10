# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A Redis outage must not look like an empty order book.

Owner decision 2026-10-09: ``AsyncRedisStateStore.load_orders`` and
``load_positions`` raise when the index cannot be read. Returning ``[]`` would
tell the caller there are no open orders or positions while Redis is down.
"""

from __future__ import annotations

import pytest

from execution.redis_state import AsyncRedisStateStore

pytestmark = pytest.mark.unit


class _UnreachableRedis:
    async def smembers(self, _key):
        raise ConnectionError("redis is down")


@pytest.mark.asyncio
async def test_load_orders_raises_when_the_index_is_unreachable():
    store = AsyncRedisStateStore(_UnreachableRedis())

    with pytest.raises(OSError):
        await store.load_orders()


@pytest.mark.asyncio
async def test_load_positions_raises_when_the_index_is_unreachable():
    store = AsyncRedisStateStore(_UnreachableRedis())

    with pytest.raises(OSError):
        await store.load_positions()
