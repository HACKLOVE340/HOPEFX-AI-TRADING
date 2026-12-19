# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""WP-04: a route-to-gate matrix derived from the code, one row per order call site.

``test_no_order_route_skips_the_gate.py`` checks MODULES with a substring
match: a module passes if a gate name appears anywhere in its text, a comment
included, and it walks only ``core, execution, brokers, ai, risk``, so
``api/``, ``mobile/``, ``brain/``, ``social/`` and ``hopefx_engine.py`` were
never looked at. Its exemptions (``NON_LIVE_ROUTES``) are sentences nothing
checks.

This file parses every production module and lists each place that reaches an
order-opening verb (``place_order`` and its siblings, including a bare
``broker.place_order`` passed to a helper). Each row gets one status:

* ``gated`` - the ENCLOSING FUNCTION refers to a pre-trade gate in code (an
  AST name or attribute, so a comment does not count);
* ``transport`` - a broker adapter in ``brokers/`` that is not a router; the
  gate belongs above an adapter, by design;
* ``exempt`` - listed in ``EXEMPT`` with a reason AND a caller that the test
  checks: the exempted function must be used only inside that caller, and the
  caller must refer to the named gate in code;
* ``open`` - listed in ``OPEN_BASELINE``. Not proven gated at the call site.
  Most are gated upstream by a caller, or are not live (backtest, scripts);
  this file does not take that on trust. The baseline may only shrink: a
  baseline row that no longer exists fails, so it has to be deleted.

Anything else fails: a new order call site must be gated, exempted with a
checkable reason, or consciously added to the baseline.

Not measured (reported as UNMEASURED, never as a pass): durable intent,
account scope and trading mode per row. Limit: dynamic dispatch
(``getattr(broker, name)``, plugin registries, ``**kwargs`` forwarding) is
invisible to a static scan, so this matrix can under-report call sites; it
does not claim completeness.

Print the matrix: ``pytest tests/unit/test_order_route_gate_matrix.py -s -k print``.
"""

from __future__ import annotations

import ast
import os
from dataclasses import dataclass
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]

#: Order-OPENING verbs: brokers/base.py ``place_order`` / ``place_market_order``
#: plus the spellings adapters and routers use for the same act. Closing verbs
#: are out of scope (closing reduces risk; the kill switch must be able to).
ORDER_VERBS = frozenset({"place_order", "submit_order", "send_order", "place_market_order", "place_limit_order"})

#: Names that mean "this function consults the pre-trade gate".
GATE_MARKERS = frozenset(
    {
        "pre_trade_gate",
        "PreTradeGate",
        "get_pre_trade_gate",
        "_require_authorization",
        "enforce_order_authorization",
    }
)

#: Brokers modules that ROUTE (choose a venue) rather than transport; they are
#: not adapters, so they get no transport status.
ROUTING_BROKER_MODULES = frozenset({"brokers/manager.py", "brokers/smart_router.py"})

_SKIP_PARTS = frozenset({"tests", "node_modules", "frontend", "venv", "dashboard", "static", "docs"})


@dataclass(frozen=True)
class Exemption:
    reason: str
    #: Function (qualified ``Class.method`` or bare name) in the SAME module that
    #: must be the only place the exempted function is used.
    only_caller: str
    #: A name/attribute the caller must use in code: the gate it consults.
    gate_in_caller: str


#: key: "path::Qualified.function" of the row's enclosing function.
EXEMPT: dict[str, Exemption] = {
    "execution/fix_router.py::FIXRouter._send_fix": Exemption(
        "FIX send, reached only from FIXRouter._route after its injected OrderGate approves",
        only_caller="FIXRouter._route",
        gate_in_caller="_gate",
    ),
    "execution/fix_router.py::FIXRouter._send_paper": Exemption(
        "paper send, reached only from FIXRouter._route after its injected OrderGate approves",
        only_caller="FIXRouter._route",
        gate_in_caller="_gate",
    ),
}

#: Not proven gated at the call site (2026-11-24). May only shrink.
#: NON_LIVE_ROUTES in test_no_order_route_skips_the_gate.py claims several of
#: these are gated upstream (execution/smart_router.py, execution/oms.py,
#: execution/advanced_orders.py); those claims are unchecked. The two
#: risk/orchestrator.py rows are ungated by design: they send nothing because
#: hedge_order_problem refuses every shipped adapter before the call.
OPEN_BASELINE: frozenset[str] = frozenset(
    {
        "ai/assistant/toolcalling.py::ToolCaller._execute",
        "ai/core/demo_operating_system.py::main",
        "ai/departments/__init__.py::<module>",
        "ai/redteam/capabilities.py::FinancialTradingSecurityAdapter._execute",
        "api/trading.py::_route_to_broker",
        "api/trading.py::_user_broker_call",
        "backtesting/engine_config.py::BacktestEngine._process_signal",
        "backtesting/enhanced_engine.py::run_comprehensive_backtest",
        "brain/brain.py::HOPEFXBrain._execute_signal",
        "brokers/manager.py::BrokerManager.carries_protective_stop",
        "brokers/manager.py::BrokerManager.place_order",
        "brokers/manager.py::BrokerManager.place_order_fix",
        "brokers/smart_router.py::BrokerConnector.place_order",
        "brokers/smart_router.py::SmartOrderRouter._execute_with_timeout",
        "core/arbitrage/cross_exchange.py::ArbitrageExecutor._emergency_hedge",
        "core/arbitrage/cross_exchange.py::ArbitrageExecutor._place_limit_order",
        "core/signal_engine.py::_place_order_and_notify",
        "core/startup_factories.py::_try_connect_factory_broker",
        "core/startup_factories.py::_try_connect_oanda",
        "execution/advanced_orders.py::BrokerOrderAdapter.submit_market_close",
        "execution/async_engine.py::AsyncExecutionEngine.batch_submit",
        "execution/async_engine.py::AsyncExecutionEngine.modify_order",
        # The same open send now captures its broker callable in this outer
        # function, before passing it into the inner breaker callback.
        "execution/engine.py::ExecutionEngine._submit_to_broker",
        "execution/fix_adapter.py::FIXAdapter.route_hook._route",
        "execution/legacy.py::<module>",
        "execution/legacy.py::PaperExecutor.close_all_positions",
        "execution/legacy.py::SmartOrderRouter.route_order",
        "execution/oms.py::ComplexOrderManager._reveal_slice",
        "execution/oms.py::OrderLifecycleManager._async_submit",
        "execution/sl_tp_monitor.py::SLTPMonitor._close_position",
        "risk/orchestrator.py::RiskOrchestrator.activate_hedge_mode",
        "risk/orchestrator.py::RiskOrchestrator.deactivate_hedge_mode",
        "scripts/paper_trading_starter.py::OANDAPaperClient.close_all_positions",
        "scripts/paper_trading_starter.py::PaperTradingRunner._tick",
        "scripts/record_venue_evidence.py::_place_and_confirm",
        "scripts/run_paper_evidence_campaign.py::run_campaign",
        "scripts/validate_ml_flow.py::stage_order_execution",
        "scripts/validate_ml_flow.py::stage_position_accounting",
        "trader_full.py::ForwardTestHarness._on_tick",
        "trader_full.py::OrderGateway.place_market_order",
    }
)


@dataclass(frozen=True)
class Row:
    path: str
    function: str
    line: int
    verb: str
    status: str

    @property
    def key(self) -> str:
        return f"{self.path}::{self.function}"


def _names_in(node: ast.AST) -> set[str]:
    out: set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name):
            out.add(sub.id)
        elif isinstance(sub, ast.Attribute):
            out.add(sub.attr)
    return out


class _Scanner(ast.NodeVisitor):
    def __init__(self, rel: str, tree: ast.Module):
        self.rel = rel
        self.tree = tree
        self.stack: list[ast.AST] = []
        self.hits: list[tuple[str, int, str, ast.AST | None]] = []

    def _enclosing_function(self) -> ast.AST | None:
        for node in reversed(self.stack):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return node
        return None

    def visit_ClassDef(self, node):
        self.stack.append(node)
        self.generic_visit(node)
        self.stack.pop()

    visit_FunctionDef = visit_ClassDef
    visit_AsyncFunctionDef = visit_ClassDef

    def visit_Compare(self, node):
        # Comparing a bound method's identity to a class method is an
        # inspection, not forwarding or invoking an order. Only suppress
        # plain attribute operands; calls nested in a comparison are visited.
        for operand in (node.left, *node.comparators):
            if isinstance(operand, ast.Attribute):
                root = operand
                while isinstance(root, ast.Attribute):
                    root = root.value
                if isinstance(root, ast.Name):
                    continue
            self.visit(operand)

    def visit_Attribute(self, node):
        if node.attr in ORDER_VERBS:
            self.hits.append((self._function_qualname(), node.lineno, node.attr, self._enclosing_function()))
        self.generic_visit(node)

    def visit_Constant(self, node):
        # Dispatch by name, e.g. api/trading.py's
        # ``_user_broker_call(user_id, "place_market_order", ...)`` or
        # ``getattr(broker, "place_order")``: the verb as an exact string literal.
        if isinstance(node.value, str) and node.value in ORDER_VERBS and self._enclosing_function() is not None:
            self.hits.append((self._function_qualname(), node.lineno, node.value, self._enclosing_function()))

    def _function_qualname(self) -> str:
        # Qualname up to and including the innermost function.
        last = -1
        for i, n in enumerate(self.stack):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                last = i
        if last < 0:
            return "<module>"
        return ".".join(n.name for n in self.stack[: last + 1])


_PARSED: dict[Path, tuple[tuple[str, Path, ast.Module], ...]] = {}


def _production_modules(root: Path):
    """(rel, path, tree) for every production module, pruning skipped dirs while walking."""
    if root not in _PARSED:
        out = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_PARTS and not d.startswith((".", "__")))
            for name in sorted(filenames):
                if not name.endswith(".py"):
                    continue
                py = Path(dirpath) / name
                try:
                    tree = ast.parse(py.read_text(encoding="utf-8", errors="replace"))
                except (SyntaxError, ValueError):
                    continue
                out.append((py.relative_to(root).as_posix(), py, tree))
        _PARSED[root] = tuple(out)
    return _PARSED[root]


def scan(root: Path) -> list[Row]:
    rows: list[Row] = []
    for rel, _py, tree in _production_modules(root):
        scanner = _Scanner(rel, tree)
        scanner.visit(tree)
        for function, line, verb, fn in scanner.hits:
            scope = fn if fn is not None else tree
            if _names_in(scope) & GATE_MARKERS:
                status = "gated"
            elif rel.startswith("brokers/") and rel not in ROUTING_BROKER_MODULES:
                status = "transport"
            else:
                status = "unclassified"
            rows.append(Row(rel, function, line, verb, status))
    return rows


def _find_function(tree: ast.Module, qualname: str) -> ast.AST | None:
    parts = qualname.split(".")
    body = tree.body
    node = None
    for part in parts:
        node = next(
            (
                n
                for n in body
                if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == part
            ),
            None,
        )
        if node is None:
            return None
        body = node.body
    return node


def check_exemption(root: Path, key: str, ex: Exemption) -> str | None:
    """None when the exemption holds; otherwise why it does not."""
    rel, qual = key.split("::")
    path = root / rel
    if not path.exists():
        return f"{rel} does not exist"
    tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    if _find_function(tree, qual) is None:
        return f"{qual} not found in {rel}"
    caller = _find_function(tree, ex.only_caller)
    if caller is None:
        return f"only_caller {ex.only_caller} not found in {rel}"
    if ex.gate_in_caller not in _names_in(caller):
        return f"{ex.only_caller} does not use {ex.gate_in_caller!r} in code"
    name = qual.split(".")[-1]
    # Every use of the exempted function in this module is inside the caller...
    uses_inside = sum(1 for n in ast.walk(caller) if isinstance(n, ast.Attribute) and n.attr == name)
    uses_total = sum(
        1
        for n in ast.walk(tree)
        if isinstance(n, (ast.Attribute, ast.Name))
        and (getattr(n, "attr", None) == name or getattr(n, "id", None) == name)
    )
    if uses_inside == 0 or uses_inside != uses_total:
        return f"{name} is used outside {ex.only_caller} ({uses_total - uses_inside} other uses)"
    # ...and nothing else in the tree refers to it.
    for other_rel, _py, other_tree in _production_modules(root):
        if other_rel != rel and name in _names_in(other_tree):
            return f"{name} is referenced from {other_rel}"
    return None


def classify(root: Path, exempt=EXEMPT, baseline=OPEN_BASELINE) -> tuple[list[Row], list[str]]:
    """The matrix, and every failure in it."""
    failures: list[str] = []
    rows: list[Row] = []
    exemption_result = {key: check_exemption(root, key, ex) for key, ex in exempt.items()}
    for row in scan(root):
        status = row.status
        if status == "unclassified":
            if row.key in exempt:
                why = exemption_result[row.key]
                status = "exempt" if why is None else "unclassified"
                if why is not None:
                    failures.append(f"{row.key} (line {row.line}): exemption does not hold: {why}")
            elif row.key in baseline:
                status = "open"
            else:
                failures.append(f"{row.key} (line {row.line}): {row.verb} with no gate, exemption or baseline entry")
        rows.append(Row(row.path, row.function, row.line, row.verb, status))
    present = {r.key for r in rows}
    for key in sorted(baseline - present):
        failures.append(f"{key}: in OPEN_BASELINE but no longer an order call site; delete it")
    for key in sorted(set(exempt) - present):
        failures.append(f"{key}: in EXEMPT but no longer an order call site; delete it")
    for key in sorted(set(exempt) & baseline):
        failures.append(f"{key}: both exempt and in the baseline")
    return rows, failures


def render(rows: list[Row]) -> str:
    lines = [
        "entry (path::function)                                   line  verb               status     "
        "durable-intent  account-scope  mode",
    ]
    for r in sorted(rows, key=lambda r: (r.status, r.path, r.line)):
        lines.append(f"{r.key:<56} {r.line:>5}  {r.verb:<18} {r.status:<10} UNMEASURED      UNMEASURED     UNMEASURED")
    lines.append("limit: dynamic dispatch (getattr, registries, **kwargs) is not seen by this scan")
    return "\n".join(lines)


# ---------------------------------------------------------------------------


def test_every_order_call_site_is_gated_exempt_or_in_the_shrinking_baseline():
    rows, failures = classify(REPO)
    assert rows, "the scan found no order call site at all; the scan is broken, not the tree clean"
    assert failures == [], "\n".join(failures)


def test_print_the_matrix():
    rows, _ = classify(REPO)
    print("\n" + render(rows))
    statuses = {r.status for r in rows}
    assert {"gated", "transport", "exempt", "open"} <= statuses, statuses


def test_every_exemption_names_a_reason():
    short = [k for k, ex in EXEMPT.items() if len(ex.reason.strip()) < 20]
    assert short == [], f"exemptions with no usable reason: {short}"


# --- the matrix can fail -----------------------------------------------------


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_a_new_unguarded_route_fails(tmp_path):
    _write(tmp_path, "api/new_route.py", "async def go(broker):\n    return await broker.place_order('XAUUSD', 1)\n")
    _, failures = classify(tmp_path, exempt={}, baseline=frozenset())
    assert any("api/new_route.py::go" in f for f in failures), failures


def test_a_gate_named_only_in_a_comment_does_not_count(tmp_path):
    """The module-level substring check passes this file; the matrix must not."""
    _write(
        tmp_path,
        "core/sneaky.py",
        "# checked by pre_trade_gate upstream\nasync def go(broker):\n    return await broker.place_order('XAUUSD', 1)\n",
    )
    _, failures = classify(tmp_path, exempt={}, baseline=frozenset())
    assert any("core/sneaky.py::go" in f for f in failures), failures


def test_a_bare_method_reference_passed_to_a_helper_is_a_call_site(tmp_path):
    _write(tmp_path, "core/helper.py", "async def go(broker, call):\n    return await call(broker.place_order, 1)\n")
    rows, _ = classify(tmp_path, exempt={}, baseline=frozenset())
    assert [r.key for r in rows] == ["core/helper.py::go"]


def test_a_gate_in_the_enclosing_function_is_gated(tmp_path):
    _write(
        tmp_path,
        "core/good.py",
        "async def go(broker, order):\n"
        "    from risk.pre_trade_gate import get_pre_trade_gate\n"
        "    get_pre_trade_gate().check(order)\n"
        "    return await broker.place_order('XAUUSD', 1)\n",
    )
    rows, failures = classify(tmp_path, exempt={}, baseline=frozenset())
    assert failures == [] and rows[0].status == "gated"


def test_an_exemption_whose_function_has_another_caller_fails(tmp_path):
    _write(
        tmp_path,
        "execution/r.py",
        "class R:\n"
        "    async def _route(self, o):\n"
        "        await self._gate.check(o)\n"
        "        return await self._send(o)\n"
        "    async def bypass(self, o):\n"
        "        return await self._send(o)\n"
        "    async def _send(self, o):\n"
        "        return await self.broker.place_order(o)\n",
    )
    ex = {"execution/r.py::R._send": Exemption("sent only after the router gate approves", "R._route", "_gate")}
    _, failures = classify(tmp_path, exempt=ex, baseline=frozenset())
    assert any("exemption does not hold" in f and "used outside" in f for f in failures), failures


def test_an_exemption_whose_caller_has_no_gate_fails(tmp_path):
    _write(
        tmp_path,
        "execution/r.py",
        "class R:\n"
        "    async def _route(self, o):\n"
        "        return await self._send(o)\n"
        "    async def _send(self, o):\n"
        "        return await self.broker.place_order(o)\n",
    )
    ex = {"execution/r.py::R._send": Exemption("sent only after the router gate approves", "R._route", "_gate")}
    _, failures = classify(tmp_path, exempt=ex, baseline=frozenset())
    assert any("does not use '_gate'" in f for f in failures), failures


def test_a_stale_baseline_entry_fails(tmp_path):
    _write(tmp_path, "core/empty.py", "x = 1\n")
    _, failures = classify(tmp_path, exempt={}, baseline=frozenset({"core/gone.py::go"}))
    assert any("no longer an order call site" in f for f in failures), failures


def test_method_identity_inspection_is_not_an_order_call_but_comparison_call_is(tmp_path):
    _write(
        tmp_path,
        "core/identity.py",
        "def identity(broker, cls):\n"
        "    return broker.place_order.__func__ is cls.place_order\n"
        "def submit(broker):\n"
        "    return broker.place_order() is not None\n",
    )
    rows = scan(tmp_path)
    assert not [row for row in rows if row.function == "identity"]
    assert [row for row in rows if row.function == "submit" and row.verb == "place_order"]
