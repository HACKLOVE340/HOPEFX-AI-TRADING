# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Shared-state outages are retryable refusals, without leaking exception text."""

from __future__ import annotations

import fakeredis
import pytest
from fastapi import HTTPException


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["list", "cancel", "submit"])
async def test_shared_state_outage_is_a_redacted_503(action, monkeypatch):
    from ai.jobs.runner import JobRunner, set_runner
    from ai.jobs.store import RedisJobStore
    from api import safe_agent_platform as api
    from api.auth import TokenPayload

    client = fakeredis.FakeRedis(decode_responses=True)
    runner = JobRunner(store=RedisJobStore(client))

    def offline(*args, **kwargs):
        raise ConnectionError("private connection details must not reach a browser")

    async def local_rate_limit(_user):
        pass

    monkeypatch.setattr(client, "hgetall", offline)
    monkeypatch.setattr(client, "pipeline", offline)
    monkeypatch.setattr(client, "set", offline)
    monkeypatch.setattr(api, "_enforce_rate_limit", local_rate_limit)
    set_runner(runner)
    try:
        with pytest.raises(HTTPException) as refused:
            user = TokenPayload(sub="alice", role="admin")
            if action == "list":
                await api.list_generations(user=user)
            elif action == "cancel":
                await api.cancel_generation("unknown-job", user=user)
            else:
                await api.submit_generation(api.GenerateRequest(prompt="research"), user=user)
        assert refused.value.status_code == 503
        assert refused.value.headers == {"Retry-After": "1"}
        assert "private connection" not in refused.value.detail
    finally:
        runner.shutdown()
        set_runner(None)
