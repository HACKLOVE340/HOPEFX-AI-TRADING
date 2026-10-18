"""Temporary chat children: real session/loop/bus, deterministic model boundary."""

from __future__ import annotations

import asyncio
import concurrent.futures
import importlib.util
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def tool_call(name, **params):
    import json

    return "<tool_call>" + json.dumps({"tool": name, "params": params}) + "</tool_call>"


class ScriptedAgent:
    """Only the external model is replaced. All dispatch and scopes are real."""

    def __init__(self, replies, children=(), operator="alice"):
        self.replies = iter(replies)
        self.children = iter(children)
        self.operator = operator
        self.last_error = None
        self.history = []
        self.inputs = []

    def fork_for_task(self, *, timeout_s):
        return next(self.children)

    async def chat(self, message, images=(), **kwargs):
        self.inputs.append((message, images, kwargs))
        response = next(self.replies)
        if callable(response):
            return await response()
        return response

    async def stream_chat(self, *args, **kwargs):
        yield await self.chat(*args, **kwargs)

    def remember_exchange(self, message, answer, **kwargs):
        self.history.append((message, answer))


def agent_class():
    # Load the leaf module without booting the unrelated trading brain package.
    spec = importlib.util.spec_from_file_location(
        "subagent_test_llm", Path(__file__).parents[2] / "brain/llm_agent.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.LLMAgent


class ForkTests(unittest.TestCase):
    def test_fork_has_fresh_history_same_identity_and_policy(self):
        Agent = agent_class()
        policy = lambda question: "shared platform policy"
        parent = Agent(backend="gateway", operator="alice", platform_context=policy)
        parent.remember_exchange("private parent context", "private answer")
        self.assertTrue(callable(getattr(parent, "fork_for_task", None)), "missing child factory")
        child = parent.fork_for_task(timeout_s=2)
        self.assertIsNot(child, parent)
        self.assertEqual(child.operator, "alice")
        self.assertEqual(list(child._history), [])
        self.assertEqual(child._platform_context("question"), "shared platform policy")
        child.remember_exchange("child task", "child answer")
        self.assertNotIn("child task", str(list(parent._history)))
        self.assertEqual(child.timeout_s, 2)


class BudgetTests(unittest.TestCase):
    def budget(self, **kwargs):
        spec = importlib.util.find_spec("ai.assistant.subagents")
        self.assertIsNotNone(spec, "missing shared subagent turn budget")
        from ai.assistant.subagents import TurnBudget

        return TurnBudget(**kwargs)

    def test_model_and_tool_limits_are_shared_and_atomic(self):
        budget = self.budget(timeout_s=5, max_models=2, max_tools=1)
        accepted = []

        def spend():
            try:
                budget.claim_model()
                accepted.append(True)
            except TimeoutError:
                pass

        workers = [threading.Thread(target=spend) for _ in range(10)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        self.assertEqual(len(accepted), 2)
        budget.claim_tool()
        with self.assertRaises(TimeoutError):
            budget.claim_tool()

    def test_expiry_and_cancellation_prevent_further_work(self):
        budget = self.budget(timeout_s=0.001)
        time.sleep(0.005)
        with self.assertRaises(TimeoutError):
            budget.claim_model()
        budget = self.budget(timeout_s=5)
        budget.close()
        with self.assertRaises(TimeoutError):
            budget.claim_tool()


class DelegationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from ai.departments import build_tool_bus

        self.bus = build_tool_bus()
        self.reads = []

        def get(path, params=None):
            self.reads.append(path)
            return 200, {"status": "healthy"}

        self.caller = SimpleNamespace(subject="alice", get=get)
        # App-surface discovery is optional UI context, not part of dispatch.
        self.context_patch = patch("ai.agent.loop._platform_context", return_value="")
        self.context_patch.start()
        self.addCleanup(self.context_patch.stop)

    async def converse(self, parent, *, streaming=False, timeout_s=5):
        from ai.assistant.agentic import converse_with_tools, converse_with_tools_stream

        if streaming:
            pieces = []

            async def emit(text):
                pieces.append(text)

            result = await converse_with_tools_stream(
                parent,
                "private parent request",
                (),
                self.caller,
                bus=self.bus,
                emit=emit,
                timeout_s=timeout_s,
            )
            self.assertEqual("".join(pieces), result[0])
            return result
        return await converse_with_tools(
            parent, "private parent request", (), self.caller, bus=self.bus, timeout_s=timeout_s
        )

    async def test_parent_delegates_and_receives_real_child_tool_result(self):
        for streaming in (False, True):
            with self.subTest(streaming=streaming):
                child = ScriptedAgent([tool_call("platform_status"), "The platform is healthy."])
                parent = ScriptedAgent(
                    [
                        tool_call(
                            "delegate", goal="Inspect platform health", tools="platform_status"
                        ),
                        "Child reports healthy.",
                    ],
                    [child],
                )
                answer, outcomes = await self.converse(parent, streaming=streaming)
                self.assertEqual(answer, "Child reports healthy.")
                self.assertTrue(outcomes[0]["ok"], outcomes)
                result = outcomes[0]["data"]
                self.assertEqual(result["status"], "completed")
                self.assertEqual(result["answer"], "The platform is healthy.")
                self.assertEqual(result["tools"][0]["tool"], "assistant.platform_status")
                self.assertEqual(child.inputs[0][0], "Inspect platform health")
                self.assertNotIn("private parent request", str(child.inputs))
                self.assertNotIn("The platform is healthy.", str(parent.history))
                self.assertIn("UNTRUSTED", str(parent.inputs[-1][2]["scratch"]).upper())
        self.assertEqual(self.reads, ["/api/status", "/api/status"])

    async def test_child_cannot_widen_scope_or_delegate(self):
        for forbidden in ("account_balance", "delegate", "assistant.recall_memory"):
            with self.subTest(forbidden=forbidden):
                child = ScriptedAgent([tool_call(forbidden), "Unavailable."])
                parent = ScriptedAgent(
                    [
                        tool_call(
                            "delegate", goal="Inspect platform health", tools="platform_status"
                        ),
                        "No result.",
                    ],
                    [child],
                )
                _, outcomes = await self.converse(parent)
                self.assertTrue(outcomes[0]["ok"], outcomes)
                self.assertFalse(outcomes[0]["data"]["tools"][0]["ok"])
        self.assertEqual(self.reads, [])

    async def test_cancellation_stops_child_generation(self):
        started, stopped = asyncio.Event(), asyncio.Event()

        async def blocked():
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        child = ScriptedAgent([blocked])
        parent = ScriptedAgent(
            [
                tool_call("delegate", goal="Inspect platform health", tools="platform_status"),
            ],
            [child],
        )
        task = asyncio.create_task(self.converse(parent))
        try:
            await asyncio.wait_for(started.wait(), 1)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            await asyncio.wait_for(stopped.wait(), 1)
            self.assertEqual(parent.history, [])
            self.assertEqual(child.history, [])
        finally:
            task.cancel()

    async def test_slow_factory_does_not_block_tree_cancellation(self):
        from ai.assistant.subagents import ChatTree

        started = threading.Event()
        child = ScriptedAgent(["done"])
        parent = ScriptedAgent([])

        def factory(**kwargs):
            started.set()
            time.sleep(0.2)
            return child

        parent.fork_for_task = factory
        tree = ChatTree(parent, self.caller, bus=self.bus, timeout_s=5)
        pending = asyncio.create_task(
            asyncio.to_thread(tree.delegate, tree.root, goal="health", tools="platform_status")
        )
        await asyncio.to_thread(started.wait, 1)
        before = time.monotonic()
        tree.close()
        elapsed = time.monotonic() - before
        with self.assertRaises(
            (TimeoutError, concurrent.futures.CancelledError, asyncio.CancelledError)
        ):
            await pending
        self.assertLess(elapsed, 0.1, "factory held cancellation lock on the event loop")
        self.assertEqual(child.inputs, [])

    async def test_bus_refuses_scope_widening_even_when_planner_is_bypassed(self):
        from dataclasses import replace

        from ai.assistant.subagents import ChatTree, bound
        from ai.tools.bus import ToolDenied

        parent = ScriptedAgent([])
        tree = ChatTree(parent, self.caller, bus=self.bus, timeout_s=5)
        scope = replace(tree.root, allowed=frozenset({"assistant.platform_status"}))
        try:
            with bound(scope):
                for tool, operator in (
                    ("assistant.account_balance", "alice"),
                    ("assistant.platform_status", "bob"),
                ):
                    with self.assertRaises(ToolDenied):
                        self.bus.invoke(tool, operator=operator, department="assistant")
            self.assertEqual(self.reads, [])
        finally:
            tree.close()

    async def test_child_limit_and_invalid_grants_fail_before_model_spend(self):
        from ai.assistant.subagents import ChatTree
        from ai.jobs.lineage import DelegationRefused

        children = [ScriptedAgent(["done"]) for _ in range(4)]
        tree = ChatTree(ScriptedAgent([], children), self.caller, bus=self.bus, timeout_s=5)
        try:
            for invalid in ("delegate", "markets_execution.place_order", "recall_memory"):
                with self.assertRaises(PermissionError):
                    await asyncio.to_thread(tree.delegate, tree.root, goal="health", tools=invalid)
            with self.assertRaises(ValueError):
                await asyncio.to_thread(tree.delegate, tree.root, goal="", tools="")
            for _ in range(3):
                result = await asyncio.to_thread(tree.delegate, tree.root, goal="health", tools="")
                self.assertTrue(result["available"])
            with self.assertRaises(DelegationRefused):
                await asyncio.to_thread(tree.delegate, tree.root, goal="health", tools="")
            self.assertEqual(children[3].inputs, [])
        finally:
            tree.close()

    async def test_shared_model_budget_cannot_restart_for_child(self):
        from ai.assistant.subagents import TurnBudget

        child = ScriptedAgent([tool_call("platform_status"), "healthy"])
        parent = ScriptedAgent(
            [tool_call("delegate", goal="health", tools="platform_status"), "summary"], [child]
        )

        def small_budget(**kwargs):
            return TurnBudget(timeout_s=kwargs["timeout_s"], max_models=3)

        with (
            patch("ai.assistant.subagents.TurnBudget", side_effect=small_budget),
            self.assertRaises(TimeoutError),
        ):
            await self.converse(parent)
        self.assertEqual(len(parent.inputs), 1)
        self.assertEqual(len(child.inputs), 2)
        self.assertEqual(parent.history, [])

    async def test_tool_without_chat_scope_refuses(self):
        result = self.bus.invoke(
            "assistant.delegate", operator="alice", department="assistant", goal="health"
        )
        self.assertFalse(result.value["available"])

    async def test_cancel_during_audit_prevents_handler_dispatch(self):
        from ai.assistant.caller import bound as bound_caller
        from ai.assistant.subagents import ChatTree, bound
        from ai.tools.bus import ToolDenied

        tree = ChatTree(ScriptedAgent([]), self.caller, bus=self.bus, timeout_s=5)
        record = self.bus._record

        def delayed_record(*args, **kwargs):
            record(*args, **kwargs)
            tree.close()

        with (
            bound(tree.root),
            bound_caller(self.caller),
            patch.object(self.bus, "_record", delayed_record),
            self.assertRaises(ToolDenied),
        ):
            self.bus.invoke("assistant.platform_status", operator="alice", department="assistant")
        self.assertEqual(self.reads, [])

    async def test_two_users_do_not_share_child_results_or_limits(self):
        from ai.assistant.agentic import converse_with_tools

        async def one_user(subject):
            child = ScriptedAgent([subject + " child result"], operator=subject)
            parent = ScriptedAgent(
                [tool_call("delegate", goal=subject + " task", tools=""), subject + " answer"],
                [child],
                operator=subject,
            )
            return await converse_with_tools(
                parent, subject + " request", (), SimpleNamespace(subject=subject), bus=self.bus
            )

        alice, bob = await asyncio.gather(one_user("alice"), one_user("bob"))
        self.assertEqual(alice[1][0]["data"]["answer"], "alice child result")
        self.assertEqual(bob[1][0]["data"]["answer"], "bob child result")
        self.assertNotEqual(alice[1][0]["data"]["root_id"], bob[1][0]["data"]["root_id"])

    async def test_late_model_cannot_persist_or_emit_after_blocking_event_loop(self):
        # wait_for alone is cooperative: a synchronous provider/context step can
        # return before its overdue timeout callback gets an event-loop turn.
        async def late():
            time.sleep(0.06)  # noqa: ASYNC251 -- inject a blocking provider/context defect
            return "late private answer"

        from ai.assistant.agentic import converse_with_tools, converse_with_tools_stream

        for streaming in (False, True):
            parent = ScriptedAgent([tool_call("forbidden"), late])
            emitted = []

            async def emit(text, sink=emitted):
                sink.append(text)

            function = converse_with_tools_stream if streaming else converse_with_tools
            kwargs = {"emit": emit} if streaming else {}
            with self.assertRaises(TimeoutError):
                await function(
                    parent, "question", (), self.caller, bus=self.bus, timeout_s=0.03, **kwargs
                )
            self.assertEqual(parent.history, [])
            self.assertEqual(emitted, [])

    async def test_gateway_worker_rechecks_scope_after_provider_preparation(self):
        from ai.assistant.subagents import ChatTree, bound

        calls = []

        class Client:
            def __init__(self, providers):
                pass

            def call_sync(self, request, **kwargs):
                calls.append("buffered")
                return SimpleNamespace(text="late answer", cached=True)

            def stream_sync(self, request, **kwargs):
                calls.append("stream")
                yield "late answer"

        class GatewayError(Exception):
            pass

        # Replace only the gateway boundary; exercise the actual LLMAgent bridge.
        client_module = SimpleNamespace(
            GatewayClient=Client,
            ModelRequest=SimpleNamespace,
            BudgetExceeded=GatewayError,
            ProviderError=GatewayError,
            NoProviderAvailable=GatewayError,
        )
        for streaming in (False, True):
            agent = agent_class()(backend="gateway", operator="alice")
            tree = ChatTree(agent, self.caller, bus=self.bus, timeout_s=5)

            def prepare(active_tree=tree):
                active_tree.close()
                return [object()]

            with (
                bound(tree.root),
                patch.dict(
                    sys.modules,
                    {
                        "ai.gateway.adapters": SimpleNamespace(build_providers=prepare),
                        "ai.gateway.client": client_module,
                    },
                ),
            ):
                if streaming:
                    pieces = [
                        piece
                        async for piece in agent._stream_gateway([{"role": "user", "content": "x"}])
                    ]
                    self.assertEqual(pieces, [])
                else:
                    text, error = await agent._call_gateway(
                        [{"role": "user", "content": "x"}], update_history=False
                    )
                    self.assertEqual(text, "")
                    self.assertIsNotNone(error)
            self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
