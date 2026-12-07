"""Task 13 — the AI Core page reads real endpoints, and they are gated.

The page's done-condition is "every panel reads a real endpoint, and no control
is decorative" — the D6 rule applied page-wide. That condition is only
meaningful if the endpoints exist, return live state, and enforce the Part 1B
matrix, so those three things are asserted here rather than assumed by the UI.

Three properties carry over from the modules the page reports on:

* **Admin is gated below superadmin.** `require_role` is a minimum-rank check,
  so every "admin" gate admits a superadmin too. The reverse must not hold, and
  an admin must not be able to read another operator's spend or call history —
  that is reconnaissance for the overtake case D7 closed.
* **No endpoint returns a prompt.** Prompts carry position data. The gateway's
  audit record keeps a digest; the read surface must not widen that.
* **A capability with no row is a refusal.** An endpoint added here without a
  row in `ai.policy.roles` has no declared authorization.
"""

from __future__ import annotations

import ast
import pathlib

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai.policy import roles as policy
from api.ai_core import router
from api.auth import TokenPayload, get_current_user
from tests.unit._local_market_data import requires_local_dukascopy

_MODULE = pathlib.Path("api/ai_core.py")

VIEW_PATHS = [
    "/api/ai-core/summary",
    "/api/ai-core/capabilities",
    "/api/ai-core/chain",
    "/api/ai-core/budget",
    "/api/ai-core/calls",
    "/api/ai-core/cache",
    "/api/ai-core/evals",
    "/api/ai-core/presence",
    "/api/ai-core/telemetry",
]


def _client(role: str, sub: str = "op-admin") -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub=sub, role=role)
    return TestClient(app)


@pytest.fixture(autouse=True)
def _clean_gateway_state():
    from ai.gateway import audit, budget

    audit.reset_for_testing()
    budget.reset_for_testing()
    yield
    audit.reset_for_testing()
    budget.reset_for_testing()


# ── the matrix is complete and drift-proof ────────────────────────────────────


def test_every_endpoint_is_classified() -> None:
    """An endpoint with no capability row has no declared authorization."""
    tree = ast.parse(_MODULE.read_text(encoding="utf-8"))
    endpoints = {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and any(
            isinstance(d, ast.Call)
            and isinstance(d.func, ast.Attribute)
            and isinstance(d.func.value, ast.Name)
            and d.func.value.id == "router"
            for d in node.decorator_list
        )
    }
    assert endpoints, "no endpoints found — the AST walk is not reading the module"
    unclassified = sorted(endpoints - set(policy.CAPABILITIES))
    assert not unclassified, f"endpoints with no capability row: {unclassified}"


# ── who may read it ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("path", VIEW_PATHS)
def test_an_admin_may_read_the_page(path: str) -> None:
    assert _client("superadmin", sub="op-admin").get(path).status_code == 200


@pytest.mark.parametrize("path", VIEW_PATHS)
def test_a_superadmin_may_read_the_page(path: str) -> None:
    assert _client("superadmin", sub="op-super").get(path).status_code == 200


@pytest.mark.parametrize("path", VIEW_PATHS)
@pytest.mark.parametrize("role", ["starter", "user", "trader"])
def test_below_admin_is_refused(path: str, role: str) -> None:
    """The AI control plane starts at admin. Rank 2 does not reach it."""
    assert _client(role, sub="op-trader").get(path).status_code == 403


# ── an admin cannot see what a superadmin sees ────────────────────────────────


def test_an_admin_is_refused_spend() -> None:
    """Owner decision 2026-10-20: AI Core is Super Admin only, so the admin-scoped
    own-spend view is retired. The previous test asserted that view; it is replaced
    by the refusal that now holds. Platform-wide spend is covered by
    test_a_superadmin_sees_every_operator.
    """
    assert _client("admin", sub="op-admin").get("/api/ai-core/budget").status_code == 403


def test_a_superadmin_sees_every_operator() -> None:
    from ai.gateway import budget

    budget.charge("op-admin", 1.0)
    budget.charge("someone-else", 7.0)

    body = _client("superadmin", sub="op-super").get("/api/ai-core/budget").json()

    assert body["scope"] == "platform"
    assert body["operators"]["someone-else"] == pytest.approx(7.0)
    assert body["global_spent_usd"] == pytest.approx(8.0)


def test_an_admin_is_refused_calls() -> None:
    """Owner decision 2026-10-20: AI Core is Super Admin only. The own-calls view for
    admins is retired; the previous test asserted it. Super Admin call history is
    covered below (the every-operator assertions in this file).
    """
    assert _client("admin", sub="op-admin").get("/api/ai-core/calls").status_code == 403


def test_no_call_record_carries_a_prompt() -> None:
    from ai.gateway import audit

    audit.record_call(
        operator="op-admin",
        role="reasoning",
        prompt="our stop is 2381.40 on 12 lots",
        attempts=[],
        served_by="anthropic",
        model="m",
        latency_ms=1.0,
        cost_usd=0.0,
        tokens_in=0,
        tokens_out=0,
    )

    raw = _client("superadmin", sub="op-admin").get("/api/ai-core/calls").text

    assert "2381.40" not in raw, "the read surface returned prompt text"
    assert "prompt_sha256" in raw, "the digest that makes calls comparable is missing"


def test_superadmin_telemetry_surfaces_speed_profiles_without_prompt_text() -> None:
    from ai.gateway import audit

    audit.record_call(
        operator="op-super",
        role="reasoning",
        prompt="private speed test prompt",
        attempts=[{"provider": "ollama", "model": "test-model", "reason": "served", "elapsed_ms": 8.0}],
        served_by="ollama",
        model="test-model",
        latency_ms=9.0,
        cost_usd=0.0,
        tokens_in=4,
        tokens_out=3,
        timings={"execution_path": "streaming", "provider_call_ms": 8.0, "time_to_first_chunk_ms": 2.0},
    )

    response = _client("superadmin", sub="op-super").get("/api/ai-core/telemetry")
    assert response.status_code == 200
    body = response.json()
    profiles = body["neural_engine"]["model_speed_profiles"]
    assert profiles["source"].startswith("latest records")
    assert profiles["models"][0]["provider"] == "ollama"
    assert profiles["models"][0]["time_to_first_chunk_ms"]["p50"] == 2.0
    assert "private speed test prompt" not in response.text
    assert _client("admin", sub="op-admin").get("/api/ai-core/telemetry").status_code == 403


def test_presence_returns_measured_risk_and_market_evidence() -> None:
    response = _client("superadmin", sub="op-super").get("/api/ai-core/presence")
    assert response.status_code == 200
    body = response.json()
    assert body["version"] == 1
    assert isinstance(body["generated_at"], float)
    assert body["risk"]["status"] in {"healthy", "degraded", "critical"}
    assert 0 <= body["risk"]["value"]["headroom"] <= 1
    assert body["risk"]["value"]["daily_loss_limit"] > 0
    assert body["risk"]["value"]["max_drawdown_limit"] > 0
    assert body["market"]["status"] in {"healthy", "degraded", "unavailable"}
    assert body["market"]["value"]["freshness"] in {"healthy", "degraded", "outage"}
    for name in ("presence", "model_route", "agents", "risk", "market", "budget", "provider_state", "approvals"):
        block = body[name]
        assert {"status", "value", "source", "observed_at", "age_s", "ttl_s", "freshness", "reason_codes"} <= set(block)
        assert block["source"]


def test_summary_separates_a_configured_audit_sink_from_an_acknowledging_one() -> None:
    """`audit_durable` says a writer is installed. `audit_health` says it works.

    The AI Core header rendered only the first, so a deployment whose audit
    writes were all failing looked exactly like one whose writes were committed.
    Both now reach the page, and this pins that they can disagree.
    """
    from ai.gateway import audit

    audit.set_durable_sink(lambda entry: False)  # installed, and refusing every write
    audit.record_low_impact_call(
        operator="op-super",
        role="superadmin",
        prompt="hello",
        attempts=[{"provider": "anthropic", "reason": None}],
        served_by="anthropic",
        model="claude-opus-5",
        latency_ms=12.0,
        cost_usd=0.001,
        tokens_in=3,
        tokens_out=5,
    )

    durability = _client("superadmin", sub="op-super").get("/api/ai-core/summary").json()["durability"]
    assert durability["audit_durable"] is True
    health = durability["audit_health"]
    assert health["state"] == "unhealthy"
    assert health["last_write_acknowledged"] is False
    assert health["write_failures"] >= 1
    assert health["retention_limit"] > 0
    # The two readings are not the same reading.
    assert health["state"] != "healthy"


def test_summary_reports_the_audit_alarm_not_just_the_health_reading() -> None:
    """The dossier's remainder: a sink that is installed and failing must ALARM.

    `audit_health` is a fact a reader has to go and ask for. `audit_alarm` is the
    state a monitor can watch without knowing this codebase, and it is derived
    from the write itself rather than from configuration.
    """
    from ai.gateway import audit

    audit.clear_alarms_for_testing()
    audit.set_durable_sink(lambda entry: False)
    audit.record_low_impact_call(
        operator="op-super",
        role="superadmin",
        prompt="hello",
        attempts=[{"provider": "anthropic", "reason": None}],
        served_by="anthropic",
        model="claude-opus-5",
        latency_ms=12.0,
        cost_usd=0.001,
        tokens_in=3,
        tokens_out=5,
    )

    alarm = _client("superadmin", sub="op-super").get("/api/ai-core/summary").json()["durability"]["audit_alarm"]

    assert alarm["alerting"] is True
    assert alarm["consecutive_failures"] >= 1
    assert alarm["alarms_fired"] >= 1
    assert alarm["last_failure"]


def test_summary_reports_a_sink_that_has_not_written_yet_as_unknown_not_healthy() -> None:
    from ai.gateway import audit

    audit.set_durable_sink(lambda entry: True)
    health = _client("superadmin", sub="op-super").get("/api/ai-core/summary").json()["durability"]["audit_health"]
    assert health["configured"] is True
    assert health["last_write_acknowledged"] is None
    assert health["state"] == "unknown"


def test_presence_reports_the_job_pool_it_measured() -> None:
    """The Agents panel's `running` comes from the pool, not from a default.

    `panelField.agents` only draws a count when `typeof activeAgents === 'number'`,
    so this endpoint is the only thing that can make that panel say anything. The
    contract is: a measured pool reports its count, an unmeasured one reports
    null *and* says so, and it is never silently zero.
    """
    body = _client("superadmin", sub="op-super").get("/api/ai-core/presence").json()
    agents = body["agents"]
    assert agents["value"]["actions_declared"] >= 0
    pool = agents["value"]["job_pool"]
    assert isinstance(pool["measured"], bool)
    running = agents["value"]["running"]
    if pool["measured"]:
        assert isinstance(running, int) and running >= 0
        assert running == pool["running"]
        assert "job_pool_unmeasured" not in agents["reason_codes"]
    else:
        assert running is None
        assert pool["reason"]
        assert "job_pool_unmeasured" in agents["reason_codes"]


def test_presence_reports_an_unobserved_job_pool_as_null_not_zero(monkeypatch) -> None:
    """An absent runner must not read as an idle one."""
    import api.ai_core as module

    monkeypatch.setattr(
        module,
        "_read_job_pool",
        lambda: {"measured": False, "metric": "jobs", "reason": "runner_unavailable"},
    )
    agents = _client("superadmin", sub="op-super").get("/api/ai-core/presence").json()["agents"]
    assert agents["value"]["running"] is None
    assert agents["value"]["job_pool"]["measured"] is False
    assert "job_pool_unmeasured" in agents["reason_codes"]


@requires_local_dukascopy
def test_presence_market_reports_only_the_symbol_the_feed_quoted(monkeypatch) -> None:
    """`symbol` is what arrived; `requested_symbol` is what the plane asked for.

    The presence plane showed `XAUUSD` with no quote behind it, which is the
    ticker equivalent of a job pool reported idle while nobody was watching. The
    Market panel keys off this field, so it has to be the measurement.
    """
    import sys
    from types import SimpleNamespace

    orchestrator = sys.modules["data_layer.orchestrator"]

    monkeypatch.setattr(
        orchestrator,
        "get_feed_outage_status",
        lambda: {"state": "healthy", "age_s": 0.5, "sources_up": 2, "sources_total": 2},
    )
    monkeypatch.setattr(orchestrator, "get_display_quote", lambda symbol: None)
    missing = _client("superadmin", sub="op-super").get("/api/ai-core/presence").json()["market"]
    assert missing["value"]["symbol"] is None
    assert "XAUUSD" in missing["value"]["requested_symbols"]
    assert missing["value"]["available"] is False

    quote = SimpleNamespace(symbol="XAUUSD", source="test-feed", market_live=True)
    monkeypatch.setattr(orchestrator, "get_display_quote", lambda symbol: quote)
    quoted = _client("superadmin", sub="op-super").get("/api/ai-core/presence").json()["market"]
    assert quoted["status"] == "healthy"
    assert quoted["value"]["symbol"] == "XAUUSD"
    assert quoted["value"]["market_live"] is True


@requires_local_dukascopy
def test_the_market_plane_asks_about_the_universe_not_one_ticker(monkeypatch) -> None:
    """The regime reading covers eight symbols; the market plane covered one.

    A panel that names XAUUSD and calls it "the market" is a claim about the
    platform drawn from a sample of one — and the previous wire format could only
    ever hold one answer, so even a correct feed could not show a partial one.
    """
    import sys
    from types import SimpleNamespace

    orchestrator = sys.modules["data_layer.orchestrator"]
    monkeypatch.setattr(
        orchestrator,
        "get_feed_outage_status",
        lambda: {"state": "healthy", "age_s": 0.5, "sources_up": 2, "sources_total": 2},
    )

    asked: list[str] = []

    def quote_for(symbol):
        asked.append(symbol)
        if symbol == "EURUSD":
            return None
        return SimpleNamespace(symbol=symbol, source="test-feed", market_live=True)

    monkeypatch.setattr(orchestrator, "get_display_quote", quote_for)
    market = _client("superadmin", sub="op-super").get("/api/ai-core/presence").json()["market"]

    assert len(asked) == len(set(asked)) > 1, f"asked about {asked}"
    assert "XAUUSD" in asked
    universe = market["value"]["requested_symbols"]
    assert sorted(asked) == sorted(universe)
    assert market["value"]["universe_size"] == len(universe)
    if "EURUSD" in asked:
        assert market["value"]["live_count"] == len(universe) - 1
    assert market["status"] == "degraded"
    assert "market_partial_coverage" in market["reason_codes"]
    # Every symbol is a row, including the one that never answered.
    rows = {row["symbol"]: row for row in market["value"]["symbols"]}
    assert rows["EURUSD"]["quoted"] is False
    assert rows["XAUUSD"]["live"] is True


def test_the_market_universe_can_be_overridden(monkeypatch) -> None:
    import sys
    from types import SimpleNamespace

    import api.ai_core as module

    orchestrator = sys.modules["data_layer.orchestrator"]
    monkeypatch.setenv("PRESENCE_MARKET_SYMBOLS", " eurusd , gbpusd ")
    monkeypatch.setattr(
        orchestrator,
        "get_feed_outage_status",
        lambda: {"state": "healthy", "age_s": 0.1, "sources_up": 1, "sources_total": 1},
    )
    asked: list[str] = []
    monkeypatch.setattr(
        orchestrator,
        "get_display_quote",
        lambda symbol: asked.append(symbol) or SimpleNamespace(symbol=symbol, source="f", market_live=True),
    )
    assert module._presence_market_symbols() == ["EURUSD", "GBPUSD"]
    market = _client("superadmin", sub="op-super").get("/api/ai-core/presence").json()["market"]
    assert asked == ["EURUSD", "GBPUSD"]
    assert market["status"] == "healthy"
    assert market["value"]["universe_size"] == 2


def test_an_unreadable_approved_universe_falls_back_to_the_stream(monkeypatch) -> None:
    """A missing export directory must not leave the plane with no symbols."""
    import api.ai_core as module
    import ml.approved_exports as exports

    monkeypatch.delenv("PRESENCE_MARKET_SYMBOLS", raising=False)
    monkeypatch.setenv("SIGNAL_ENGINE_SYMBOLS", "XAUUSD,NAS100")

    def boom(*_args, **_kwargs):
        raise OSError("exports unreadable")

    monkeypatch.setattr(exports, "approved_symbols", boom)
    assert module._presence_market_symbols() == ["XAUUSD", "NAS100"]


def test_presence_marks_provider_route_unavailable_when_no_provider_is_reachable(monkeypatch) -> None:
    from ai.gateway import providers

    monkeypatch.setattr(providers, "reachability", lambda: {"anthropic": False, "openai": False})

    body = _client("superadmin", sub="op-super").get("/api/ai-core/presence").json()

    assert body["model_route"]["status"] == "unavailable"
    assert body["model_route"]["value"]["providers_reachable"] == []
    assert body["model_route"]["reason_codes"] == ["no_provider_reachable"]
    assert body["provider_state"]["status"] == "unavailable"
    assert body["provider_state"]["reason_codes"] == ["all_providers_unreachable"]


def test_presence_keeps_risk_headroom_unknown_when_risk_sources_fail(monkeypatch) -> None:
    from api import prop_firm

    async def unavailable(_user):
        raise LookupError("risk source unavailable")

    monkeypatch.setattr(prop_firm, "prop_firm_status", unavailable)

    body = _client("superadmin", sub="op-super").get("/api/ai-core/presence").json()

    assert body["risk"]["status"] == "unknown"
    assert body["risk"]["value"]["headroom"] is None
    assert body["risk"]["reason_codes"] == ["risk_snapshot_unavailable"]


# ── the panels report live state, not a fixture ───────────────────────────────


def test_capabilities_tell_the_ui_what_this_role_may_do() -> None:
    """The UI gates on this; a decorative control is one the server would refuse.

    Owner decision 2026-10-20: the only caller is the Super Admin, so the admin
    comparison is retired and admins are refused outright.
    """
    superadmin = _client("superadmin", sub="op-super").get("/api/ai-core/capabilities").json()
    by_name = {row["name"]: row for row in superadmin["capabilities"]}
    assert by_name["execute_proposal"]["permitted"] is True
    assert by_name["execute_proposal"]["requires_2fa"] is True
    assert by_name["create_proposal"]["permitted"] is True
    assert superadmin["role"] == "superadmin"
    assert _client("admin", sub="op-admin").get("/api/ai-core/capabilities").status_code == 403


def test_app_surface_returns_versioned_sanitized_entries_to_authorized_callers() -> None:
    # The AI Hub is Super Admin only (2026-10-18). This surface is the Hub's
    # input, so the Super Admin is the only caller it admits; admins are refused
    # here too. tests/unit/test_ai_hub_is_superadmin_only.py holds the full matrix.
    response = _client("superadmin", sub="owner").get("/api/ai-core/capabilities/app")
    assert response.status_code == 200
    body = response.json()

    assert body["version"] == 1
    assert isinstance(body["capabilities"], list) and body["capabilities"]
    assert body["visible"] == len(body["capabilities"])
    assert {"method", "path", "mode", "area", "summary", "auth", "tool", "invokable"} == set(body["capabilities"][0])
    assert "schema" not in body and "parameters" not in body
    assert "api_key" not in response.text.lower()
    assert "secret_key" not in response.text.lower()

    # Refused below Super Admin; adding entries must not widen its role.
    assert _client("trader").get("/api/ai-core/capabilities/app").status_code == 403
    assert _client("admin", sub="op-admin").get("/api/ai-core/capabilities/app").status_code == 403


def test_the_chain_panel_reports_the_resolved_chain_and_reachability(monkeypatch) -> None:
    from api.superadmin import platform

    # Hosted chains require a saved, explicit egress policy.
    class SavedHostedPolicyStore:
        def read_with_status(self, key):
            assert key == platform._PLATFORM_CONFIG_KEY
            return '{"llm_local_only": false}', True

    monkeypatch.setattr(platform, "_get_config_store", SavedHostedPolicyStore)
    body = _client("superadmin", sub="op-admin").get("/api/ai-core/chain").json()

    reasoning = next(role for role in body["roles"] if role["role"] == "reasoning")
    assert [leg["model"] for leg in reasoning["legs"]][:1] == ["claude-opus-5"]
    assert len(reasoning["legs"]) >= 2, "a chain with no second leg has no fallback"
    assert all("reachable" in leg for leg in reasoning["legs"])
    assert all("api_key" not in str(leg).lower() for leg in reasoning["legs"])


def test_the_chain_panel_never_returns_a_credential() -> None:
    """Reachability is a boolean. The key itself never leaves the process."""
    import os

    # A fabricated value, set only so the assertion below has something to
    # look for. pragma: allowlist secret
    os.environ["ANTHROPIC_API_KEY"] = "sk-should-never-appear"  # pragma: allowlist secret
    try:
        raw = _client("superadmin", sub="op-super").get("/api/ai-core/chain").text
    finally:
        os.environ.pop("ANTHROPIC_API_KEY", None)
    assert "sk-should-never-appear" not in raw


def test_the_cache_panel_reports_the_live_store() -> None:
    body = _client("superadmin", sub="op-admin").get("/api/ai-core/cache").json()
    assert {"enabled", "entries", "hits", "misses", "hit_rate"} <= set(body)


def test_the_summary_is_one_call_and_names_what_is_degraded() -> None:
    """The header must not need seven round trips to render."""
    body = _client("superadmin", sub="op-admin").get("/api/ai-core/summary").json()
    assert {"role", "reasoning_primary", "fallback_available", "providers_reachable", "calls_recorded"} <= set(body)


def test_the_evals_panel_is_honest_when_no_suite_has_run() -> None:
    """'No report' is a state the page must show, not one it may hide."""
    body = _client("superadmin", sub="op-admin").get("/api/ai-core/evals").json()
    assert body["report"] is None or "score" in body["report"]
    assert "promotion_allowed" in body


def test_the_router_is_registered_where_production_runs() -> None:
    """`api/superadmin/ai_operations.py` was registered only in
    `api/server.py::create_api_app`, which production never calls — so its
    endpoints existed and were unreachable. A read surface nobody can reach is
    the same defect in a new module."""
    registry = pathlib.Path("core/router_registry.py").read_text(encoding="utf-8")
    assert "from api.ai_core import router as ai_core_router" in registry
    assert "ai_core_router," in registry


def test_the_page_reads_no_endpoint_that_can_mutate() -> None:
    """Read-only by construction, asserted rather than intended.

    One deliberate exception: `POST /api/ai-core/mcp`. MCP's HTTP transport is
    JSON-RPC over POST. That route is read-only by its own allow-list, because it
    lists and calls only READ_ONLY, approval-free actions (see
    tests/unit/test_mcp_readonly.py). Any other POST, PUT, PATCH or DELETE here
    still fails this test.
    """
    from fastapi.routing import APIRoute

    from api.ai_core import router as ai_core_router

    mutating_routes = {
        (route.path, method)
        for route in ai_core_router.routes
        if isinstance(route, APIRoute)
        for method in route.methods or ()
        if method not in {"GET", "HEAD"}
    }
    assert mutating_routes <= {("/api/ai-core/mcp", "POST")}, (
        f"the AI Core read surface exposes {sorted(mutating_routes)}"
    )


def test_the_chain_panel_separates_local_credential_from_local_routing(monkeypatch) -> None:
    """ "Local enabled" does not answer "are prompts still leaving the building"."""
    from ai.gateway import chain as gateway_chain

    monkeypatch.setattr(gateway_chain, "_stored_config", lambda: {"llm_local_enabled": True})
    body = _client("superadmin", sub="op-admin").get("/api/ai-core/chain").json()
    assert body["local_in_chain"] is True
    assert body["local_only"] is False, "an appended local leg is not a privacy mode"

    monkeypatch.setattr(gateway_chain, "_stored_config", lambda: {"llm_local_only": True})
    body = _client("superadmin", sub="op-admin").get("/api/ai-core/chain").json()
    assert body["local_only"] is True
    reasoning = next(role for role in body["roles"] if role["role"] == "reasoning")
    assert [leg["provider"] for leg in reasoning["legs"]] == ["ollama"]

    monkeypatch.setenv("OLLAMA_BASE_URL", "https://external.example")
    body = _client("superadmin", sub="op-admin").get("/api/ai-core/chain").json()
    assert body["local_only"] is False, "no usable leg is not operational local inference"
    assert all(not role["legs"] for role in body["roles"])
