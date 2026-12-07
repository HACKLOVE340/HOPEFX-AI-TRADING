# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The eval runner's own call-budget lane (ADR 0064 item 4).

A benchmark is thousands of calls; the operator velocity brake is 120 calls an
hour and counts free local calls too, because a call count is the only limit a
local runaway loop can trip. Raising that brake for evals would weaken it for
every real user, so the ADR chose a separate lane instead, with four rules this
file proves by running calls through `GatewayClient.call_sync`:

1. The lane exists only when the owner configured all of its numbers. With any
   number missing or invalid, `eval-runner` is metered exactly as before.
2. It is selected by identity inside the process, never by a request field:
   the operator must be `eval-runner` AND the call must run inside
   `budget.eval_lane_session()`, which only eval code opens. Either alone lands
   in the ordinary 120-call lane.
3. Lane calls never touch the real-user counters: not the per-operator or
   global monthly spend, not the velocity window, not the shared store.
4. The real-user cap is unchanged: an ordinary operator is still refused at
   call 121 while an eval session is open in the same process.
"""

from __future__ import annotations

import ast
import pathlib
import threading

import pytest

from ai.gateway import budget

pytestmark = pytest.mark.unit

_REPO = pathlib.Path(__file__).resolve().parents[2]
_NOT_PRODUCTION = frozenset(
    {".claude", ".git", ".local_ci", ".venv", "venv", "node_modules", "site-packages", "tests", "__pycache__"}
)

_LANE_ENV = {
    "AI_EVAL_LANE_MAX_CALLS_PER_WINDOW": "500",
    "AI_EVAL_LANE_MONTHLY_USD": "5",
    "AI_EVAL_LANE_MAX_CALLS_PER_MONTH": "2000",
}


class _FreeLocalAdapter:
    """A local (free) vendor that answers everything."""

    supports_images = False
    supports_streaming = False

    def __init__(self) -> None:
        self.calls = 0

    def complete(self, *, model, prompt, timeout_s, **_kw):
        self.calls += 1

        class _R:
            text = "ok"
            cost_usd, tokens_in, tokens_out = 0.0, 3, 1

        return _R()


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    from ai.gateway import audit, breakers

    for name in _LANE_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("APP_ENV", "development")
    budget.reset_for_testing()
    audit.reset_for_testing()
    breakers.reset_for_testing()
    budget.set_limits(per_operator_usd=100.0, global_usd=1000.0)
    yield
    budget.reset_for_testing()
    audit.reset_for_testing()
    breakers.reset_for_testing()


@pytest.fixture
def lane_configured(monkeypatch):
    for name, value in _LANE_ENV.items():
        monkeypatch.setenv(name, value)


@pytest.fixture
def gateway():
    from ai.gateway.client import GatewayClient

    adapter = _FreeLocalAdapter()
    return GatewayClient({"ollama": adapter}, cache=None), adapter


def _ask(client, operator: str):
    from ai.gateway.client import ModelRequest

    return client.call_sync(ModelRequest(prompt="hello", role="fast"), operator=operator)


def _calls_until_refused(client, operator: str, limit: int) -> int:
    """How many calls succeed before the budget refuses; `limit` bounds the loop."""
    from ai.gateway.client import BudgetExceeded

    for made in range(limit):
        try:
            _ask(client, operator)
        except BudgetExceeded:
            return made
    return limit


# ── 1. off unless the owner configured it ───────────────────────────────────


def test_the_lane_does_not_exist_without_configuration():
    assert budget.eval_lane_limits() is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"AI_EVAL_LANE_MAX_CALLS_PER_WINDOW": ""},
        {"AI_EVAL_LANE_MONTHLY_USD": "nan"},
        {"AI_EVAL_LANE_MONTHLY_USD": "inf"},
        {"AI_EVAL_LANE_MAX_CALLS_PER_MONTH": "0"},
        {"AI_EVAL_LANE_MAX_CALLS_PER_WINDOW": "-5"},
        {"AI_EVAL_LANE_MONTHLY_USD": "lots"},
    ],
)
def test_any_missing_or_invalid_number_means_no_lane(monkeypatch, lane_configured, overrides):
    for name, value in overrides.items():
        monkeypatch.setenv(name, value)
    assert budget.eval_lane_limits() is None


def test_an_unconfigured_lane_leaves_the_eval_runner_on_the_ordinary_cap(gateway):
    client, _ = gateway
    cap = budget.DEFAULT_MAX_CALLS_PER_WINDOW
    with budget.eval_lane_session():
        made = _calls_until_refused(client, budget.EVAL_LANE_OPERATOR, cap + 10)
    assert made == cap


# ── 2. selected by identity, never by a label alone ─────────────────────────


def test_the_eval_runner_inside_a_session_goes_past_the_user_cap(lane_configured, gateway):
    client, adapter = gateway
    cap = budget.DEFAULT_MAX_CALLS_PER_WINDOW
    with budget.eval_lane_session():
        made = _calls_until_refused(client, budget.EVAL_LANE_OPERATOR, cap + 30)
    assert made == cap + 30, "the lane should admit more than the real-user cap"
    assert adapter.calls == cap + 30


def test_the_lane_enforces_its_own_call_cap(monkeypatch, lane_configured, gateway):
    monkeypatch.setenv("AI_EVAL_LANE_MAX_CALLS_PER_WINDOW", "7")
    client, _ = gateway
    with budget.eval_lane_session():
        made = _calls_until_refused(client, budget.EVAL_LANE_OPERATOR, 50)
    assert made == 7


def test_the_lane_enforces_its_monthly_call_cap(monkeypatch, lane_configured, gateway):
    monkeypatch.setenv("AI_EVAL_LANE_MAX_CALLS_PER_MONTH", "4")
    client, _ = gateway
    with budget.eval_lane_session():
        made = _calls_until_refused(client, budget.EVAL_LANE_OPERATOR, 50)
    assert made == 4


def test_the_lane_enforces_its_own_monthly_spend_ceiling(lane_configured):
    with budget.eval_lane_session():
        budget.charge(budget.EVAL_LANE_OPERATOR, 5.0)
        allowed, reason = budget.check(budget.EVAL_LANE_OPERATOR, 0.0)
    assert allowed is False
    assert "eval lane" in reason


def test_the_eval_label_without_a_session_is_metered_as_an_ordinary_operator(lane_configured, gateway):
    """A user whose `sub` happened to be `eval-runner` gets the ordinary lane."""
    client, _ = gateway
    cap = budget.DEFAULT_MAX_CALLS_PER_WINDOW
    made = _calls_until_refused(client, budget.EVAL_LANE_OPERATOR, cap + 10)
    assert made == cap


def test_a_session_does_not_lend_the_lane_to_another_operator(lane_configured, gateway):
    client, _ = gateway
    cap = budget.DEFAULT_MAX_CALLS_PER_WINDOW
    with budget.eval_lane_session():
        made = _calls_until_refused(client, "user-42", cap + 10)
    assert made == cap


def test_a_thread_started_inside_a_session_does_not_inherit_the_lane(lane_configured):
    """contextvars do not cross a plain thread, so a fan-out falls back to the
    ordinary lane rather than silently using the eval one."""
    seen: list[bool] = []
    with budget.eval_lane_session():
        worker = threading.Thread(target=lambda: seen.append(budget.eval_lane_active(budget.EVAL_LANE_OPERATOR)))
        worker.start()
        worker.join()
        assert budget.eval_lane_active(budget.EVAL_LANE_OPERATOR) is True
    assert seen == [False]
    assert budget.eval_lane_active(budget.EVAL_LANE_OPERATOR) is False


def test_only_eval_code_opens_a_session():
    """Static check: no production module outside ai/evals/ calls the activator."""
    offenders: list[str] = []
    scanned: set[str] = set()
    for path in _REPO.rglob("*.py"):
        rel = path.relative_to(_REPO).as_posix()
        parts = set(path.relative_to(_REPO).parts)
        if parts & _NOT_PRODUCTION or rel.startswith("ai/evals/"):
            continue
        if rel == "ai/gateway/budget.py":
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        scanned.add(rel)
        if "eval_lane_session" not in text:
            continue
        for node in ast.walk(ast.parse(text)):
            if (isinstance(node, ast.Attribute) and node.attr == "eval_lane_session") or (
                isinstance(node, ast.Name) and node.id == "eval_lane_session"
            ):
                offenders.append(rel)
                break
    # The scan is live: it read the production callers of the gateway.
    assert {"api/chat.py", "ai/gateway/client.py", "ai/improve/patcher.py"} <= scanned
    assert offenders == []


# ── 3. lane calls never touch the real-user counters ────────────────────────


def test_lane_calls_leave_every_user_counter_unchanged(lane_configured, gateway):
    client, _ = gateway
    _ask(client, "user-42")
    budget.charge("user-42", 1.25)
    before = (
        budget.recent_calls(None),
        budget.recent_spend(None),
        budget.total_spent(),
        budget.spent("user-42"),
        budget.recent_calls(budget.EVAL_LANE_OPERATOR),
        budget.spent(budget.EVAL_LANE_OPERATOR),
    )
    with budget.eval_lane_session():
        for _ in range(40):
            _ask(client, budget.EVAL_LANE_OPERATOR)
        budget.charge(budget.EVAL_LANE_OPERATOR, 0.5)
    after = (
        budget.recent_calls(None),
        budget.recent_spend(None),
        budget.total_spent(),
        budget.spent("user-42"),
        budget.recent_calls(budget.EVAL_LANE_OPERATOR),
        budget.spent(budget.EVAL_LANE_OPERATOR),
    )
    assert after == before
    status = budget.eval_lane_status()
    assert status["configured"] is True
    assert status["month_calls"] == 41
    assert status["month_usd"] == pytest.approx(0.5)


def test_lane_calls_never_reach_the_shared_store(lane_configured, gateway):
    class _Store:
        shared = True

        def __init__(self) -> None:
            self.writes: list[str] = []

        def get_spend(self, period):
            return {}

        def add_spend(self, period, operator, cost):
            self.writes.append(f"spend:{operator}")

        def record_event(self, ts, operator, cost):
            self.writes.append(f"event:{operator}")

        def window_events(self, since_ts):
            return []

    store = _Store()
    budget.set_store(store)
    client, _ = gateway
    with budget.eval_lane_session():
        for _ in range(5):
            _ask(client, budget.EVAL_LANE_OPERATOR)
    assert store.writes == []


def test_the_lane_keeps_its_own_audit(lane_configured, gateway):
    client, _ = gateway
    with budget.eval_lane_session():
        _ask(client, budget.EVAL_LANE_OPERATOR)
    records = budget.eval_lane_audit()
    kinds = [r["event"] for r in records]
    assert "admitted" in kinds and "charged" in kinds
    assert all(r["operator"] == budget.EVAL_LANE_OPERATOR for r in records)


def test_a_lane_refusal_is_audited(monkeypatch, lane_configured):
    monkeypatch.setenv("AI_EVAL_LANE_MAX_CALLS_PER_WINDOW", "1")
    with budget.eval_lane_session():
        budget.charge(budget.EVAL_LANE_OPERATOR, 0.0)
        allowed, _ = budget.check(budget.EVAL_LANE_OPERATOR, 0.0)
    assert allowed is False
    assert budget.eval_lane_audit()[-1]["event"] == "refused"


def test_paid_lane_attempts_are_refused_in_a_deployed_environment(monkeypatch, lane_configured):
    """The lane counter is process-local; a deployed environment requires a
    shared counter for paid traffic, so a paid eval attempt is refused there."""
    monkeypatch.setenv("APP_ENV", "production")
    with budget.eval_lane_session(), pytest.raises(RuntimeError, match="eval lane"):
        budget.reserve(budget.EVAL_LANE_OPERATOR, 0.01)


def test_reset_clears_lane_state(lane_configured):
    with budget.eval_lane_session():
        budget.charge(budget.EVAL_LANE_OPERATOR, 0.25)
    assert budget.eval_lane_status()["month_calls"] == 1
    budget.reset_for_testing()
    assert budget.eval_lane_status()["month_calls"] == 0
    assert budget.eval_lane_audit() == ()


# ── 4. the real-user cap is unchanged ───────────────────────────────────────


def test_the_real_user_cap_is_still_120(lane_configured, gateway):
    assert budget.DEFAULT_MAX_CALLS_PER_WINDOW == 120
    client, _ = gateway
    with budget.eval_lane_session():
        for _ in range(30):
            _ask(client, budget.EVAL_LANE_OPERATOR)
        made = _calls_until_refused(client, "user-42", 200)
    assert made == 120


def test_the_lane_identity_is_the_eval_runners_operator():
    from ai.evals.runner import EVAL_OPERATOR

    assert budget.EVAL_LANE_OPERATOR == EVAL_OPERATOR


def test_the_eval_runner_asks_inside_a_session(monkeypatch, lane_configured):
    """`ai/evals/runner.py` opens the session, so the committed gate suite uses
    the lane when (and only when) the owner configured it."""
    from ai.evals import runner
    from ai.evals.cases import DEFAULT_CASES

    observed: list[bool] = []

    class _Client:
        def call_sync(self, request, *, operator):
            observed.append(budget.eval_lane_active(operator))

            class _R:
                text = "x"
                model = "m"
                attempts = ()

            return _R()

    runner._gateway_ask(DEFAULT_CASES[0], client=_Client())
    assert observed == [True]
