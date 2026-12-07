# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Community chat fan-out across processes through a REAL local Redis.

Moved out of `test_community_cross_worker_and_privacy.py` on 2026-12-07 because
it exercises only the router's subscriber (`api/community_chat.py`), never the
store: kept beside the store tests, it was paired with `api/community_store.py`
by the per-module coverage gate and pushed that module's run past its budget.

The fan-out subscriber had never executed and had no reconnect: one Redis drop
ended cross-worker delivery and ban eviction for the life of the process. This
measures two processes on one host, not two deployed API workers.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.unit._community import BOB

pytestmark = pytest.mark.unit
REPO = Path(__file__).resolve().parents[2]


# ── a real Redis, a second process ───────────────────────────────────────────


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start_redis(port: int) -> subprocess.Popen:
    proc = subprocess.Popen(
        [shutil.which("redis-server"), "--port", str(port), "--bind", "127.0.0.1", "--save", "", "--appendonly", "no"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return proc
        except OSError:
            time.sleep(0.05)
    proc.kill()
    pytest.skip("redis-server did not start")


_PUBLISHER = """
import json, sys
from api import community_chat as cc
envelope = json.loads(sys.argv[1])
assert cc._publish(envelope), "publish failed"
print(cc._WORKER_ID)
"""


def _other_worker_publishes(port: int, envelope: dict) -> str:
    child_env = {k: v for k, v in os.environ.items() if not k.startswith("REDIS_")}
    child_env.update({"REDIS_URL": f"redis://127.0.0.1:{port}/0", "APP_ENV": "test", "PYTHONPATH": str(REPO)})
    out = subprocess.run(
        [sys.executable, "-c", _PUBLISHER, json.dumps(envelope)],
        cwd=REPO,
        env=child_env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert out.returncode == 0, out.stderr[-2000:]
    return out.stdout.strip().splitlines()[-1]


@pytest.mark.skipif(shutil.which("redis-server") is None, reason="no local redis-server")
def test_frames_cross_processes_through_a_real_redis_and_survive_a_restart(monkeypatch):
    from api import community_chat as cc

    port = _free_port()
    for key in [k for k in os.environ if k.startswith("REDIS_")]:
        monkeypatch.delenv(key)
    monkeypatch.setenv("REDIS_URL", f"redis://127.0.0.1:{port}/0")
    monkeypatch.setenv("APP_ENV", "test")
    redis_proc = _start_redis(port)
    got: list[dict] = []
    closed: list[int] = []

    class Sock:
        async def send_json(self, frame):
            got.append(frame)

        async def close(self, code):
            closed.append(code)

    async def wait_for(cond, timeout=15.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if cond():
                return True
            await asyncio.sleep(0.05)
        return False

    async def scenario():
        nonlocal redis_proc
        sock = Sock()
        cc._CHAT_CONNECTIONS["general"] = [sock]
        cc._SOCKET_OWNER[sock] = BOB
        task = asyncio.create_task(cc._subscribe_forever())
        try:
            assert await wait_for(lambda: cc._SUBSCRIBER.get("connected")), "subscriber never connected"
            # Another process publishes a frame: it reaches this worker's socket.
            frame = {"type": "message", "message": {"id": "from-other-process"}}
            other = await asyncio.to_thread(
                _other_worker_publishes, port, {"kind": "frame", "room_id": "general", "frame": frame}
            )
            assert other != cc._WORKER_ID
            assert await wait_for(lambda: len(got) == 1), got
            # This worker's own frame: delivered locally once, its echo ignored.
            await cc._fanout("general", {"type": "message", "message": {"id": "mine"}})
            await asyncio.sleep(0.5)
            assert [f["message"]["id"] for f in got] == ["from-other-process", "mine"]
            # Redis restarts; the subscriber reconnects and eviction still crosses processes.
            redis_proc.kill()
            redis_proc.wait()
            assert await wait_for(lambda: not cc._SUBSCRIBER.get("connected")), "drop not noticed"
            redis_proc = _start_redis(port)
            assert await wait_for(lambda: cc._SUBSCRIBER.get("connected"), timeout=40), "never reconnected"
            await asyncio.to_thread(_other_worker_publishes, port, {"kind": "evict", "target": BOB, "room_id": None})
            assert await wait_for(lambda: closed == [cc.WS_EVICTED]), closed
        finally:
            task.cancel()
            try:
                await task
            except BaseException:  # nosec B110 — cancelled on purpose
                pass

    try:
        asyncio.run(scenario())
    finally:
        cc._CHAT_CONNECTIONS.clear()
        cc._SOCKET_OWNER.clear()
        redis_proc.kill()
        redis_proc.wait()
