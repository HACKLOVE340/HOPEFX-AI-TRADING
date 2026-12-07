#!/usr/bin/env python3
"""HOPEFX AI Operating System — runnable demonstration.

    python -m ai.core.demo_operating_system

Shows the full cycle end to end: eight specialist agents, mission
planning, structured collaboration, verification, knowledge persistence,
experience learning, capability governance, and the world model — with
the local model wired in if Ollama is reachable.

Nothing in this demo places a trade, trains a model, or promotes a
capability. Those paths print the approval request they would raise.
"""

from __future__ import annotations

import logging
import sys

_VERIFIED_THRESHOLD = 12

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")


def _hr(title: str) -> None:
    print(f"\n{'─' * 74}\n  {title}\n{'─' * 74}")


def _try_local_model() -> tuple[object, str]:
    """Attach the existing local inference engine if a backend is up."""
    try:
        from ai.assistant.inference import get_inference_engine

        engine = get_inference_engine()
        status = engine.startup()
        if not status.healthy:
            failed = [b.name for b in status.backends if not b.available]
            return None, f"no inference backend is healthy (unavailable: {failed})"
        backend = engine.active_backend

        def _generate(prompt: str) -> str:
            return engine.generate(prompt)

        return _generate, f"local model via backend '{backend}'"
    except Exception as exc:
        return None, f"local model unavailable: {exc} (heuristic analysis only)"


def main() -> int:
    from ai.agent.agents import AgentRole
    from ai.core.unified_intelligence import UnifiedIntelligenceEngine
    from ai.security.blueteam import ControlCategory, ControlStatus

    engine = UnifiedIntelligenceEngine(knowledge_path=".hopefx/knowledge.json")

    _hr("1. THE AGENT NETWORK")
    for agent in engine.list_agents():
        dept = agent["department"] or "— (cross-departmental)"
        exec_right = "CAN AUTHORISE" if agent["can_execute"] else "advisory only"
        print(f"  {agent['role']:<13} {agent['name']:<28} {exec_right:<13} {dept}")
    print(
        f"\n  {len(engine.list_agents())} specialist agents; exactly one holds "
        f"authority, and it only authorises — it does not act."
    )

    _hr("2. WIRING THE LOCAL MODEL")
    gen, note = _try_local_model()
    if gen is not None:
        engine.set_generate_fn(gen)
    print(f"  {note}")

    _hr("3. BLUE-TEAM: WHAT ARE WE ACTUALLY DEFENDING?")
    bt = engine.blue_team
    bt.register_surface("POST /api/orders", "endpoint", requires_auth=True)
    bt.register_surface("agent tool bus", "tool", requires_auth=True)
    bt.register_surface("public health check", "endpoint", requires_auth=False)
    bt.assess_control(
        ControlCategory.AUTHENTICATION,
        "JWT verification",
        ControlStatus.PRESENT,
        0.95,
        evidence=["ai/auth verified in existing test suite"],
    )
    bt.assess_control(
        ControlCategory.RATE_LIMITING,
        "per-IP rate limits",
        ControlStatus.ABSENT,
        0.0,
        gaps=["no limiter on /api/orders"],
    )
    bt.assess_control(
        ControlCategory.AGENT_BOUNDARY,
        "agent tool allowlists",
        ControlStatus.PRESENT,
        0.9,
        evidence=["AgentToolBridge enforces per-role allowlists"],
    )
    cov = bt.coverage_report()
    print(f"  controls assessed : {cov['controls_assessed']}")
    print(f"  coverage          : {cov['coverage_ratio']:.0%}")
    print(f"  absent            : {cov['absent_controls']}")
    for cat, data in cov["by_category"].items():
        print(f"    {cat:<18} effectiveness {data['avg_effectiveness']:.2f}")

    rem = bt.propose_remediation(
        "Add per-IP rate limiting to /api/orders",
        "Token bucket, 10 req/s burst 20, keyed by authenticated operator.",
        ControlCategory.RATE_LIMITING,
        priority="high",
    )
    print(f"\n  remediation proposed: {rem.title}")
    print(f"  state: {rem.state.value} — applying requires explicit approval")

    _hr("4. THE WORLD MODEL: WHAT DO WE BELIEVE, AND HOW MUCH?")
    engine.world.set_market(
        "XAUUSD",
        2650.40,
        regime="trending_up",
        volatility=0.012,
        liquidity="normal",
        is_synthetic=False,
        source="live feed",
    )
    engine.world.set_market("BTCUSD", 96000.0, is_synthetic=True, source="synthetic generator")
    engine.world.observe("open_positions", 2, confidence=0.95, source="broker")
    print(f"  markets tracked   : {len(engine.world.market_snapshot())}")
    print(f"  synthetic markets : {len(engine.world.synthetic_markets())} (flagged, never silently trusted)")
    for issue in engine.world.consistency_check():
        print(f"  ⚠ {issue}")

    _hr("5. A MISSION, END TO END")
    result = engine.run_mission(
        mission="Assess whether current risk limits are adequate given XAUUSD volatility",
        objective="Produce evidence-backed findings and recommendations; change nothing",
        constraints=["advisory only", "no live trading"],
    )
    print(f"  completed in {result.duration_ms:.0f}ms across {len(result.team.results)} agent runs\n")
    for r in result.team.results:
        print(f"  ▸ {r.agent_role:<13} {r.status:<10} {len(r.findings)} findings  confidence {r.confidence:.2f}")
    print(f"\n  FINDINGS ({len(result.findings)}):")
    for f in result.findings[:6]:
        print(f"    • {f[:100]}")
    print(f"\n  VERIFICATION: {result.verification['status']}")
    for c in result.verification["challenges"][:3]:
        print(f"    ? {c[:100]}")

    _hr("6. WHAT THE MISSION TAUGHT THE SYSTEM")
    print(f"  knowledge nodes added : {len(result.knowledge_added)}")
    print(f"  capability gaps noted : {len(result.gaps_noted)}")
    if result.issues:
        for i in result.issues:
            print(f"  ⚠ {i}")
    if result.approval_required:
        print("\n  APPROVAL REQUESTS (the engine will not proceed alone):")
        for a in result.approval_required:
            print(f"    → {a}")

    _hr("7. CAPABILITY GOVERNANCE: EVOLUTION PROPOSES, NEVER GRANTS")
    from ai.learning.capability_evolution import GapSeverity

    gap = engine.evolution.note_gap(
        wanted="cross-exchange arbitrage scanning",
        reason="no second exchange data source is wired",
        severity=GapSeverity.BLOCKING,
        encountered_in=result.mission,
    )
    prop = engine.evolution.propose(
        "arbitrage_scan",
        "Would close the blocking gap for cross-exchange opportunity detection",
        addresses_gaps=[gap.gap_id],
        risk="high",
    )
    print(f"  gap noted    : {gap.wanted} ({gap.severity.value})")
    print(f"  proposal     : {prop.capability_name} — state '{prop.state}'")
    print(
        f"  capability registered? {engine.evolution.capability('arbitrage_scan') is not None}"
        "  ← proposing grants nothing"
    )

    _hr("8. AGENT BOUNDARIES HOLD")
    for role, tool in [
        (AgentRole.RESEARCH, "place_order"),
        (AgentRole.TRADING, "place_order"),
        (AgentRole.TRADING, "get_price"),
    ]:
        out = engine.agent_tool(role, tool, operator="demo")
        verdict = "ALLOWED" if out["allowed"] else "DENIED"
        print(f"  {role.value:<10} → {tool:<12} {verdict}")
        if not out["allowed"]:
            print(f"      {out['reason'][:88]}")

    _hr("9. SYSTEM STATE")
    s = engine.summary()
    print(f"  agents          : {s['agents']}")
    print(f"  tool bus        : {'attached' if s['tool_bus_attached'] else 'not attached'}")
    print(f"  knowledge nodes : {s['knowledge']['node_count']}")
    print(f"  outcomes        : {s['experience']['outcomes']}")
    print(f"  capabilities    : {s['capabilities']['by_maturity']}")
    print(f"  live trading    : {'ENABLED' if engine.world.can('live_trading') else 'disabled'}")
    print(f"  model training  : {'ENABLED' if engine.world.can('model_training') else 'disabled'}")

    _hr("10. FINE-TUNING PIPELINE (structure only — no GPU, no download)")
    from ai.learning.finetune_pipeline import DatasetCurator, LoRAConfig

    # Unverified mission output is NOT training data. Curation draws only
    # from verified nodes, so this run — whose findings nobody has
    # confirmed — correctly yields nothing.
    curator = DatasetCurator(knowledge_graph=engine.knowledge)
    ds_raw = curator.curate_from_knowledge_graph("mission_knowledge")
    ok_raw, issues_raw = curator.validate(ds_raw)
    print(f"  curated from unverified missions : {ds_raw.size} examples")
    print(f"  passes training preconditions    : {ok_raw}")
    for i in issues_raw[:2]:
        print(f"    – {i}")

    # Now verify knowledge the way an operator would, and re-curate.
    verified = 0
    for node in engine.knowledge.query_by_type("knowledge"):
        if verified >= _VERIFIED_THRESHOLD:
            break
        engine.knowledge.verify_node(node.node_id, True)
        verified += 1
    ds = curator.curate_from_knowledge_graph("verified_knowledge")
    ok, issues = curator.validate(ds)
    print(f"\n  after verifying {verified} nodes      : {ds.size} examples")
    print(f"  verified ratio                   : {ds.verified_ratio:.0%}")
    print(f"  checksum                         : {ds.checksum}")
    print(f"  passes training preconditions    : {ok}")
    for i in issues[:2]:
        print(f"    – {i}")

    if ok:
        from ai.learning.finetune_pipeline import LoRAConfig as _C

        job = engine.finetune.create_job("demo_job", ds, _C(base_model="llama3"))
        print(f"  training job state               : {job.state.value}")
        report = engine.finetune.evaluate_adapter(
            job,
            {
                "accuracy": 0.86,
                "faithfulness": 0.91,
                "hallucination_rate": 0.04,
                "domain_relevance": 0.88,
            },
            baseline_accuracy=0.86,
        )
        print(
            f"  evaluation                       : "
            f"{'PASSED' if report.passed else 'FAILED'} "
            f"(acc {report.accuracy:.2f}, faith {report.faithfulness:.2f}, "
            f"halluc {report.hallucination_rate:.2f})"
        )
        req = engine.finetune.request_promotion(job)
        print(
            f"  promotion                        : approved={req['approved']}, "
            f"owner approval required={req.get('requires_owner_approval')}"
        )
    print(f"  LoRA config                      : r={LoRAConfig().r}, {LoRAConfig().quantization} quantisation")
    print("  → training itself needs a GPU and is gated behind evaluation thresholds and owner approval")

    print(f"\n{'═' * 74}")
    print("  Cycle complete. The system knows more than it did, and its powers")
    print("  are exactly what they were. That is the design.")
    print(f"{'═' * 74}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
