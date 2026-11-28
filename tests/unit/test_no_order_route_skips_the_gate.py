"""Every route that can place an order must consult the pre-trade gate.

F277 closed the department route. This checks the rest of the tree, because the
defect was never one bad function — it was that "the gate is enforced upstream"
was believed in several places at once, and each of them was a plain function.

Measured before this: `core.arbitrage.cross_exchange.ArbitrageExecutor.execute()`
placed two live limit orders with no gate reference anywhere in the module (one
grep hit total, and it was a comment). Nothing imports it today, which is why the
fix is refusal rather than rewiring: a gate on a path nobody can exercise is a
fix nobody can verify.

The general rule this file enforces: an order-placing module either references the
pre-trade gate, or is on an explicit list of modules whose orders are *not* live
(simulation, backtest, test doubles). It cannot simply omit it.

`--id F279`
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

#: Where the gate belongs, and where it does not.
#:
#: A BROKER ADAPTER IS A TRANSPORT. `brokers/oanda.py` sending an order that the
#: engine already authorized is correct layering; putting a risk gate in every
#: adapter would mean N copies of the limits, and N copies drift. The rule is
#: therefore about ORCHESTRATION: anything that decides to trade must be gated.
#:
#: The modules below still need a reason, because "it's just plumbing" is how the
#: department route was justified before it filled 101x notional. Each one was read
#: to confirm it either forwards an already-authorized order or does not trade at
#: all.
NON_LIVE_ROUTES: dict[str, str] = {
    "brokers/paper_trading.py": "the simulator itself; it is the thing being gated",
    "brokers/base.py": "abstract interface, no implementation",
    "brokers/manager.py": "checks the kill switch; forwards to the selected adapter",
    # Was "runs AFTER the gate, on an already-authorized request", which is
    # false: brain/nuclear_supervisor.py and the admin /nuclear and superadmin
    # hedge routes trigger it, and none runs a pre-trade gate first.
    # It sends nothing today because no shipped adapter accepts its call.
    "risk/orchestrator.py": "ungated nuclear hedge; refused before the call by hedge_order_problem",
    "execution/smart_router.py": "reached only from engine.py after its gate",
    "execution/oms.py": "order state machine; engine.py gates before it is reached",
    "execution/execution.py": "order construction helpers called from the gated engine",
    "execution/broker_call.py": "the transport seam: submits an already-authorized order",
    # Was "venue routing for an already-authorized order", which was false for
    # core/main_loop.py: it built FIXRouter() with no gate, so bus orders were
    # authorized by nobody. The router now refuses construction without a gate
    # and reads the kill switch before every order; both of its production
    # constructors inject RiskManagerGate (see the test at the end of this file).
    "execution/fix_router.py": "venue routing; refuses construction without an injected OrderGate",
    "execution/advanced_orders.py": "bracket/OCO children of an authorized parent",
    "brokers/smart_router.py": "reached only through the manager",
    "ai/agent/agents.py": "agent loop, routes through the department handler",
}

#: Adapters and transports — checked for shape, not for a gate.
_TRANSPORT_PREFIXES = ("brokers/",)

GATE_MARKERS = (
    "pre_trade_gate",
    "PreTradeGate",
    "_require_authorization",
    "get_pre_trade_gate",
)


def _modules_placing_orders() -> list[Path]:
    out: list[Path] = []
    for path in (REPO / "core", REPO / "execution", REPO / "brokers", REPO / "ai", REPO / "risk"):
        if not path.is_dir():
            continue
        for py in path.rglob("*.py"):
            if "/tests/" in str(py) or "__pycache__" in str(py):
                continue
            try:
                text = py.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if "place_order(" in text and "def place_order" not in text.replace("def place_order(", ""):
                pass
            if ".place_order(" in text or "await exchange.place_order(" in text:
                out.append(py)
    return out


def test_every_order_placing_module_is_gated_or_declared():
    """The rule. An omission is not allowed to be silent."""
    offenders: list[str] = []
    for path in _modules_placing_orders():
        rel = path.relative_to(REPO).as_posix()
        if rel in NON_LIVE_ROUTES:
            continue
        # Broker adapters are transports: the gate is above them, by design.
        # `brokers/manager.py` is the exception because it *routes*, and it checks
        # the kill switch there, which is why it is declared below.
        if rel.startswith(_TRANSPORT_PREFIXES) and rel != "brokers/manager.py":
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if not any(marker in text for marker in GATE_MARKERS):
            offenders.append(rel)
    assert offenders == [], (
        "these modules place orders without referencing the pre-trade gate and are not on the "
        f"declared non-live list: {offenders}. Add the gate, or add the module to NON_LIVE_ROUTES "
        "with a reason."
    )


def test_the_declared_non_live_list_is_not_a_dumping_ground():
    """Every exemption must point at a module that exists and really does trade nothing."""
    missing = [rel for rel in NON_LIVE_ROUTES if not (REPO / rel).exists()]
    assert missing == [], f"NON_LIVE_ROUTES names modules that do not exist: {missing}"

    empty_reason = [rel for rel, why in NON_LIVE_ROUTES.items() if len(why.strip()) < 15]
    assert empty_reason == [], f"these exemptions give no usable reason: {empty_reason}"


# ---------------------------------------------------------------------------
# The arbitrage executor specifically
# ---------------------------------------------------------------------------


def _opportunity(size=1.0):
    from decimal import Decimal

    from core.arbitrage.cross_exchange import ArbitrageOpportunity

    # The executor multiplies these by Decimal factors (`buy_price * 1.001`), so
    # they must be Decimal, not float — a float here fails with a TypeError from
    # inside the multiplication, after authorization has already passed.
    return ArbitrageOpportunity(
        buy_exchange="binance",
        sell_exchange="kraken",
        symbol="BTCUSD",
        buy_price=Decimal("100.0"),
        sell_price=Decimal("101.0"),
        size=Decimal(str(size)),
        gross_profit=Decimal("1.0"),
        net_profit=Decimal("0.9"),
        profit_bps=90.0,
        execution_time_ms=500,
        confidence=0.9,
    )


def _executor():
    from core.arbitrage.cross_exchange import ArbitrageExecutor

    return ArbitrageExecutor()


def test_an_arbitrage_leg_is_blocked_when_the_gate_blocks(monkeypatch):
    """Two legs are two orders. Neither was checked."""
    from core.arbitrage.cross_exchange import ArbitrageRiskError
    import risk.pre_trade_gate as gate_module

    def _block(self, _order):
        raise gate_module.TradeBlockedError(
            reason_code="POSITION_SIZE", detail="too big", checks_failed=["position_size"]
        )

    monkeypatch.setattr(gate_module.PreTradeGate, "check", _block)

    import asyncio

    with pytest.raises(ArbitrageRiskError, match="blocked by the pre-trade gate"):
        asyncio.run(_executor().execute(_opportunity(), exchanges={"binance": None, "kraken": None}))


def test_an_arbitrage_leg_fails_closed_when_the_gate_cannot_load(monkeypatch):
    """A gate that disables itself when inconvenient is not a gate.

    This has to break the IMPORT, not the constructor. My first version patched
    `PreTradeGate.__init__`, which still imports fine and therefore exercised the
    BLOCKED path, not the load-failure path — so changing the load handler from
    "catch Exception, refuse" to "catch ZeroDivisionError" left it green. The only
    way to reach that branch is for the import itself to fail, which is also the
    real scenario: a damaged install or a circular import, not a risk block.
    """
    import sys

    from core.arbitrage.cross_exchange import ArbitrageRiskError

    # Make the module unimportable: a None entry in sys.modules raises ImportError.
    monkeypatch.setitem(sys.modules, "risk.pre_trade_gate", None)
    monkeypatch.delitem(sys.modules, "risk.pre_trade_gate", raising=False)
    monkeypatch.setitem(sys.modules, "risk.pre_trade_gate", None)

    import asyncio

    with pytest.raises(ArbitrageRiskError, match="could not be loaded"):
        asyncio.run(_executor().execute(_opportunity(), exchanges={"binance": None, "kraken": None}))


def test_no_order_is_sent_when_authorization_fails(monkeypatch):
    """The refusal must happen BEFORE either leg is submitted."""
    import risk.pre_trade_gate as gate_module
    from core.arbitrage.cross_exchange import ArbitrageRiskError

    dispatched: list[str] = []

    def _block(self, _order):
        raise gate_module.TradeBlockedError(reason_code="KILL_SWITCH_ACTIVE", detail="halted")

    monkeypatch.setattr(gate_module.PreTradeGate, "check", _block)

    async def _record(*_a, **_k):
        dispatched.append("sent")
        return {"ok": True}

    monkeypatch.setattr(_executor(), "_place_limit_order", _record)

    import asyncio

    ex = _executor()
    monkeypatch.setattr(ex, "_place_limit_order", _record)
    with pytest.raises(ArbitrageRiskError):
        asyncio.run(ex.execute(_opportunity(), exchanges={"binance": object(), "kraken": object()}))

    assert dispatched == [], "an order reached the exchange before authorization"


def test_both_legs_are_authorized_separately(monkeypatch):
    """The gate's limits are per-order; a hedged pair is two orders."""
    import risk.pre_trade_gate as gate_module

    seen: list[str] = []

    def _record(self, order):
        seen.append(order.side)
        from risk.pre_trade_gate import GateResult

        return GateResult(order=order, checks_passed=["kill_switch"])

    monkeypatch.setattr(gate_module.PreTradeGate, "check", _record)

    import asyncio

    ex = _executor()

    async def _noop(*_a, **_k):
        # Shape matters: `execute()` reads ["filled"] on each leg result.
        return {"filled": True, "fill_price": 100.0}

    monkeypatch.setattr(ex, "_place_limit_order", _noop)
    asyncio.run(ex.execute(_opportunity(), exchanges={"binance": object(), "kraken": object()}))

    assert seen == ["BUY", "SELL"], f"legs authorized were {seen}, expected buy then sell"


# ---------------------------------------------------------------------------
# The master control loop
# ---------------------------------------------------------------------------
#
# The structural scan above proves a gate is REFERENCED. That is not the same as
# proving it RUNS, and the mutation that deleted the gate call in
# `master_control._execute_signal` survived the first version of this file
# untouched. Source-level rules need behavioural pins underneath them, or they
# only catch deletions of the string.


class _FakeBroker:
    def __init__(self) -> None:
        self.orders: list[dict] = []

    def carries_protective_stop(self) -> bool:
        # The loop refuses a broker path that cannot carry its stop loss.
        return True

    def place_order(self, **kwargs):
        self.orders.append(kwargs)

        class _O:
            order_id = "sim-1"

        return _O()


def _mcc_with_broker(monkeypatch):
    """Build a MasterControl with a fake broker injected and a priced symbol."""
    from decimal import Decimal

    import core.startup_factories as factories
    import core.mcc.master_control as mcc_module

    broker = _FakeBroker()
    monkeypatch.setattr(factories, "get_broker_manager", lambda *a, **k: broker, raising=False)

    # The loop now sizes DOWN to the gate's own cap (PreTradeGate.max_quantity)
    # before calling check(), and refuses below one unit. On the default 100k
    # singleton the 1% risk-per-trade cap permits ~0.4 units at 2,400, so the loop
    # would refuse before these tests reach the check() they stub. A fresh real
    # RiskManager with an account large enough that the cap does not bind keeps
    # these tests about what they assert: whether check() decides.
    import risk.manager as rm_module

    funded = rm_module.RiskManager(initial_balance=10_000_000.0)
    monkeypatch.setattr(rm_module, "get_risk_manager", lambda: funded)

    cls = next(obj for obj in vars(mcc_module).values() if isinstance(obj, type) and hasattr(obj, "_execute_signal"))
    instance = cls.__new__(cls)
    instance.current_prices = {"XAU_USD": Decimal("2400.00")}
    return instance, broker


def _run_signal(instance, action="BUY", confidence=0.9):
    import asyncio

    coro = instance._execute_signal({"action": action, "confidence": confidence, "strength": 1.0})
    if asyncio.iscoroutine(coro):
        return asyncio.run(coro)
    return coro


def test_the_master_control_loop_does_not_place_an_order_the_gate_blocked(monkeypatch):
    """THE path that runs the platform had no risk check at all.

    `raw_qty = max(1.0, round(confidence * 10, 2))` sized the order from a
    confidence number — it never saw an account. So the gate is the only thing
    standing between a 0.9 confidence and a broker market order.
    """
    import risk.pre_trade_gate as gate_module

    instance, broker = _mcc_with_broker(monkeypatch)

    def _block(self, order):
        raise gate_module.TradeBlockedError(
            reason_code="POSITION_SIZE",
            detail="10 units of XAU_USD on this balance",
            checks_failed=["position_size"],
        )

    monkeypatch.setattr(gate_module.PreTradeGate, "check", _block)

    _run_signal(instance)

    assert broker.orders == [], "the master control loop placed an order the pre-trade gate had blocked"


def test_the_master_control_loop_refuses_when_the_gate_cannot_run(monkeypatch):
    """Missing risk infrastructure must stop trading, not skip the check."""
    import risk.pre_trade_gate as gate_module

    instance, broker = _mcc_with_broker(monkeypatch)

    def _explode(self, order):
        raise RuntimeError("risk manager unavailable")

    monkeypatch.setattr(gate_module.PreTradeGate, "check", _explode)

    _run_signal(instance)

    assert broker.orders == [], "an exception in the gate was treated as permission"


def test_the_master_control_loop_does_place_an_authorized_order(monkeypatch):
    """The gate must not be a wall — an authorized signal still trades.

    Without this, deleting the order entirely would pass the two tests above.
    """
    import risk.pre_trade_gate as gate_module

    instance, broker = _mcc_with_broker(monkeypatch)

    def _pass(self, order):
        from risk.pre_trade_gate import GateResult

        return GateResult(order=order, checks_passed=["position_size"])

    monkeypatch.setattr(gate_module.PreTradeGate, "check", _pass)

    _run_signal(instance)

    assert len(broker.orders) == 1, "an authorized signal did not reach the broker"
    assert broker.orders[0]["symbol"] == "XAU_USD"


def test_every_production_fix_router_is_built_with_a_real_gate():
    """The exemption above holds only while every constructor injects a gate."""
    from unittest.mock import MagicMock, patch

    import core.main_loop as ml_mod
    from execution.order_gate import AlwaysAllowGate, RiskManagerGate
    from execution.paper_runner import PaperRunner

    inert = MagicMock()
    with patch.multiple(
        ml_mod,
        MarketIngest=MagicMock(return_value=inert),
        NewsCalendarFeed=MagicMock(return_value=inert),
        StrategyEngine=MagicMock(return_value=inert),
        Gatekeeper=MagicMock(return_value=inert),
        FaultGuard=MagicMock(return_value=inert),
    ):
        main_loop_router = ml_mod.MainLoop()._router
    for router in (main_loop_router, PaperRunner()._build_router()):
        assert isinstance(router._gate, RiskManagerGate)
        assert not isinstance(router._gate, AlwaysAllowGate)


_CENSUS_SKIP_PARTS = frozenset(
    {"tests", ".git", ".claude", "__pycache__", "node_modules", ".venv", "venv", ".local_ci", "frontend"}
)


def _fix_router_constructions(root: Path) -> tuple[list[tuple[str, int, list[str]]], list[str]]:
    """Every ``FIXRouter(...)`` call in non-test source, found by AST.

    AST, not grep: docstrings and comments mention ``FIXRouter()`` as prose, and
    a text match would either flag them or (to avoid that) miss real calls.
    Returns ``(calls, unparseable)``; each call is ``(path, line, problems)``.
    """
    import ast

    calls: list[tuple[str, int, list[str]]] = []
    unparseable: list[str] = []
    for py in root.rglob("*.py"):
        rel = py.relative_to(root)
        if _CENSUS_SKIP_PARTS.intersection(rel.parts):
            continue
        try:
            text = py.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "FIXRouter" not in text:
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            unparseable.append(rel.as_posix())
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else None
            if name != "FIXRouter":
                continue
            problems: list[str] = []
            gate_kw = [k for k in node.keywords if k.arg == "gate"]
            if not gate_kw:
                problems.append("no gate= argument")
            for sub in ast.walk(node):
                if (isinstance(sub, ast.Name) and sub.id == "AlwaysAllowGate") or (
                    isinstance(sub, ast.Attribute) and sub.attr == "AlwaysAllowGate"
                ):
                    problems.append("passes AlwaysAllowGate")
                    break
            calls.append((rel.as_posix(), node.lineno, problems))
    return calls, unparseable


def test_every_fix_router_in_source_is_built_with_a_gate():
    """Census, not a list: a new FIXRouter() anywhere outside tests is caught."""
    calls, unparseable = _fix_router_constructions(REPO)

    assert unparseable == [], f"could not parse, so could not census: {unparseable}"
    found = {path for path, _line, _p in calls}
    # Harness is live: the two known production constructors must be seen.
    assert {"core/main_loop.py", "execution/paper_runner.py"} <= found, found
    offenders = [f"{p}:{line}: {', '.join(probs)}" for p, line, probs in calls if probs]
    assert offenders == [], f"FIXRouter built without a real gate: {offenders}"


def test_the_constructor_census_catches_an_offending_call(tmp_path):
    """The census must be able to fail. tmp_path is a fresh root, so the scanner
    is not skipping it the way a path under tests/ would be skipped."""
    pkg = tmp_path / "svc"
    pkg.mkdir()
    (pkg / "bare.py").write_text("from execution.fix_router import FIXRouter\nr = FIXRouter()\n")
    (pkg / "allow.py").write_text(
        "from execution.order_gate import AlwaysAllowGate\n"
        "import execution.fix_router as fr\n"
        "r = fr.FIXRouter(gate=AlwaysAllowGate())\n"
    )
    (pkg / "prose.py").write_text('"""Example: router = FIXRouter()"""\n# FIXRouter()\n')

    calls, _ = _fix_router_constructions(tmp_path)
    by_file = {p: probs for p, _l, probs in calls}

    assert by_file["svc/bare.py"] == ["no gate= argument"]
    assert by_file["svc/allow.py"] == ["passes AlwaysAllowGate"]
    assert "svc/prose.py" not in by_file, "a docstring or comment was counted as a call"


def test_the_master_control_loop_authorizes_the_quantity_it_actually_sends(monkeypatch):
    """The gate must see the same size the broker does.

    A gate that is told 1 unit while 10 are sent is decoration.
    """
    import risk.pre_trade_gate as gate_module

    seen: list[float] = []

    def _record(self, order):
        seen.append(float(order.quantity))
        from risk.pre_trade_gate import GateResult

        return GateResult(order=order, checks_passed=["position_size"])

    monkeypatch.setattr(gate_module.PreTradeGate, "check", _record)

    instance, broker = _mcc_with_broker(monkeypatch)
    _run_signal(instance, confidence=0.9)

    assert seen, "the gate was never consulted"
    assert len(broker.orders) == 1
    assert seen[0] == float(broker.orders[0]["quantity"]), (
        f"gate authorized {seen[0]} but {broker.orders[0]['quantity']} was sent"
    )
