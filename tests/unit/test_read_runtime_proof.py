# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Real orchestration with fake ToolBus; isolated route bodies, not HTTP evidence."""

from __future__ import annotations

import ast
import asyncio
import copy
import importlib.util
import sys
import threading
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from ai.jobs.read_pool import ReadPool

ROOT = Path(__file__).resolve().parents[2]
RUNTIME_SOURCE = ROOT / "ai/agent/runtime.py"
API_SOURCE = ROOT / "api/safe_agent_platform.py"


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tool = lambda: SimpleNamespace(allowed=True, value="evidence")
        departments = types.ModuleType("ai.departments")
        departments.DEPARTMENTS = {"research"}
        departments.implemented_actions = lambda: [
            SimpleNamespace(name="research.read", risk=SimpleNamespace(name="READ_ONLY"))
        ]
        departments.build_tool_bus = lambda **kw: SimpleNamespace(invoke=lambda *a, **k: self.tool())
        agent_bus = types.ModuleType("ai.bus.agent_bus")
        # ai/bus/__init__.py re-exports these names from the real module, so a
        # stub must provide them too or importing the orchestrator fails.
        agent_bus.AgentBus = type("AgentBus", (), {})
        agent_bus.Delivery = type("Delivery", (), {})
        agent_bus.Subscription = type("Subscription", (), {})
        agent_bus.get_agent_bus = lambda: SimpleNamespace(
            publish=lambda *a, **k: SimpleNamespace(delivered=1, failed=(), fanout="", rejected="")
        )
        self.modules = patch.dict(sys.modules, {"ai.departments": departments, "ai.bus.agent_bus": agent_bus})
        self.modules.start()
        spec = importlib.util.spec_from_file_location("_read_runtime_proof", RUNTIME_SOURCE)
        self.runtime = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = self.runtime
        spec.loader.exec_module(self.runtime)
        self.pool = ReadPool(1, 1)
        self.runtime._READ_POOL = self.pool

        async def tick():
            # This runner needs a timer to service cross-thread loop wakeups.
            while True:
                await asyncio.sleep(0.01)

        self.ticker = asyncio.create_task(tick())

    async def asyncTearDown(self):
        self.pool.shutdown()
        self.ticker.cancel()
        await asyncio.gather(self.ticker, return_exceptions=True)
        self.modules.stop()
        sys.modules.pop("_read_runtime_proof", None)

    async def run_read(self, **kw):
        return await self.runtime.execute_read_only(
            request="read evidence", tools=["research.read"], operator="owner", **kw
        )

    async def test_tool_refusal_is_not_success(self):
        self.tool = lambda: SimpleNamespace(allowed=False, value="forbidden evidence")
        report = await self.run_read()
        self.assertEqual(report["errors"], {"tool-1": "tool_refused"})
        self.assertFalse(report["results"]["complete"])
        self.assertEqual(report["results"]["results"], {})

    async def test_missing_permission_fails_closed(self):
        self.tool = lambda: SimpleNamespace(value="no permission attestation")
        report = await self.run_read()
        self.assertEqual(report["errors"], {"tool-1": "tool_refused"})

    async def test_truthy_nonboolean_permission_fails_closed(self):
        self.tool = lambda: SimpleNamespace(allowed="false", value="invalid permission")
        report = await self.run_read()
        self.assertEqual(report["errors"], {"tool-1": "tool_refused"})

    async def test_allowed_tool_returns_evidence(self):
        report = await self.run_read()
        self.assertTrue(report["results"]["complete"])
        self.assertEqual(report["results"]["results"], {"tool-1": "evidence"})

    async def test_sync_entry_shares_pool_context_and_permission_guard(self):
        import contextvars

        marker = contextvars.ContextVar("sync_operator")
        marker.set("owner")
        for allowed in (True, False, "false"):
            with self.subTest(allowed=allowed):
                plan = self.runtime.orchestrator.decompose(
                    "read evidence",
                    [
                        self.runtime.Step("one", "research", "read"),
                    ],
                )
                tool_bus = SimpleNamespace(invoke=lambda *a, **k: SimpleNamespace(allowed=allowed, value=marker.get()))
                report = self.runtime.execute(
                    plan,
                    tool_bus=tool_bus,
                    agent_bus=self.runtime.get_agent_bus(),
                    operator="owner",
                    max_parallel=1,
                )
                if allowed is True:
                    self.assertEqual(report.results, {"one": "owner"})
                    self.assertTrue(report.succeeded)
                else:
                    self.assertEqual(report.failures, {"one": "tool_refused"})
                    self.assertFalse(report.succeeded)

    async def test_timeout_keeps_physical_reservation_and_cancels_waiter(self):
        release = threading.Event()
        started = threading.Event()
        calls = 0

        def block():
            nonlocal calls
            calls += 1
            started.set()
            if not release.wait(5):
                raise TimeoutError("test release was not signalled")
            return SimpleNamespace(allowed=True, value="late")

        self.tool = block
        first = asyncio.create_task(self.run_read(deadline_s=0.5))
        try:
            for _ in range(100):
                if started.is_set():
                    break
                await asyncio.sleep(0.01)
            self.assertTrue(started.is_set())
            second = asyncio.create_task(self.run_read(deadline_s=0.5))
            reports = await asyncio.gather(first, second)
            self.assertTrue(all(r["errors"] == {"tool-1": "deadline_exhausted"} for r in reports))
            self.assertEqual(self.pool.snapshot()["reserved"], 1)
            self.assertEqual(self.pool.snapshot()["queued"], 0)
            self.assertEqual(calls, 1)
        finally:
            release.set()

    async def test_blank_operator_is_refused(self):
        with self.assertRaises(ValueError):
            await self.runtime.execute_read_only(request="read", tools=["research.read"], operator=" ")


class RouteScopeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Tasks live in api.state_store.SafePlatformState (97108ffcf). Only the
        # config store underneath is replaced, so the ownership filter exercised
        # is the production `SafePlatformState.get_task(created_by=...)`.
        from api.state_store import SafePlatformState, config_store

        self.stored: dict = {}

        def _get(key, default=None):
            return self.stored.get(key, default)

        def _set(key, value, changed_by="system"):
            self.stored[key] = value
            return True

        def _delete(key):
            self.stored.pop(key, None)
            return True

        for name, fake in (
            ("get", _get),
            ("set", _set),
            ("delete", _delete),
            ("get_with_status", lambda key: (_get(key), True)),
        ):
            patcher = patch.object(config_store, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.state = SafePlatformState()
        self.stored[SafePlatformState.KEY_TASKS] = [
            {"id": "foreign", "created_by": "bob", "prompt": "private"},
            {"id": "legacy", "prompt": "owner unknown"},
        ]

    def tasks(self):
        return self.stored[self.state.KEY_TASKS]

    def routes(self):
        source = ast.parse(API_SOURCE.read_text())
        names = {
            "list_supervisor_tasks",
            "cancel_supervisor_task",
            "plan_supervisor_task",
            "approve_supervisor_task",
            "delegate_supervisor_task",
            "request_external_research",
            "execute_supervisor_task",
        }
        nodes = [n for n in source.body if isinstance(n, ast.AsyncFunctionDef) and n.name in names]
        # approve shares its refusal rule with the review routes through this
        # helper, so it is extracted alongside the routes that call it.
        helpers = [n for n in source.body if isinstance(n, ast.FunctionDef) and n.name == "_review_refusal"]
        self.assertEqual(len(helpers), 1, "approve's refusal helper must be extracted with it")
        for helper in helpers:
            helper.returns = None
            for arg in helper.args.args:
                arg.annotation = None
        # Extract the actual route bodies; dependencies/routing are not exercised.
        for node in nodes:
            node.decorator_list = []
            node.returns = None
            node.args.defaults = []
            for arg in node.args.args:
                arg.annotation = None

        class Refused(Exception):
            def __init__(self, status_code, detail):
                self.status_code = status_code

        namespace = {
            "safe_platform_state": self.state,
            "copy": copy,
            "HTTPException": Refused,
            "_enforce_rate_limit": AsyncMock(),
            "_consume_research_budget": AsyncMock(),
        }
        module = ast.fix_missing_locations(ast.Module(body=helpers + nodes, type_ignores=[]))
        exec(compile(module, str(API_SOURCE), "exec"), namespace)
        self.assertEqual(len(nodes), 7, "all six task mutations and the list must be covered")
        return namespace, Refused

    async def test_foreign_and_unowned_task_mutations_return_404(self):
        namespace, refused = self.routes()
        user = SimpleNamespace(sub="alice")
        for name, fn in namespace.items():
            if not name.endswith("supervisor_task") and name != "request_external_research":
                continue
            for task_id in ("foreign", "legacy", "missing"):
                with self.subTest(route=name, task=task_id):
                    argument = (
                        task_id
                        if name in {"cancel_supervisor_task", "approve_supervisor_task"}
                        else SimpleNamespace(task_id=task_id)
                    )
                    # approve also takes the reviewed digest; the refusals
                    # below are decided before it is read, so none is sent.
                    extra = (None,) if name == "approve_supervisor_task" else ()
                    with self.assertRaises(refused) as failure:
                        await fn(argument, user, *extra)
                    # Approval must be a different person than the creator, so
                    # it is not creator-scoped: an existing task without a
                    # reviewable plan is refused 409, a missing one 404.
                    expected = 409 if name == "approve_supervisor_task" and task_id != "missing" else 404
                    self.assertEqual(failure.exception.status_code, expected)
        self.assertEqual(
            self.tasks(),
            [
                {"id": "foreign", "created_by": "bob", "prompt": "private"},
                {"id": "legacy", "prompt": "owner unknown"},
            ],
        )
        namespace["_consume_research_budget"].assert_not_awaited()

    async def test_task_list_hides_foreign_and_legacy_prompts(self):
        namespace, _ = self.routes()
        self.tasks().append({"id": "mine", "created_by": "alice"})
        result = await namespace["list_supervisor_tasks"](SimpleNamespace(sub="alice"))
        self.assertEqual(result["items"], [{"id": "mine", "created_by": "alice"}])
        result["items"][0]["id"] = "changed"
        self.assertEqual(self.tasks()[-1]["id"], "mine")
