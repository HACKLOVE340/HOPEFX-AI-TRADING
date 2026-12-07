# HOPEFX AI Operating System

Volumes V–XII of the AI Operating System, implemented. This document
describes what exists, what it refuses to do, and how to see it working.

**Companion documents:** `DIRECTIVE_IMPLEMENTATION_REPORT.md` (volumes
I–IV, §1–§16), `DEPLOYMENT_GUIDE.md` (§16 deployment).

---

## The one rule

The system gets more capable over time. It does not get more powerful.

Capability and *authority* are separate. The knowledge graph grows with
every mission; the world model learns what it does not know; proposals
accumulate. But nothing in this subsystem can place a trade, promote a
model, apply a security remediation, or grant itself a capability. Each
of those returns a request for owner approval and stops there.

That is not caution for its own sake. A system that knows everything the
organisation knows is exactly the wrong system to give unilateral
authority, because its mistakes are organisation-wide.

---

## What was built

| Volume | Module | What it does |
|---|---|---|
| §V | `ai/agent/agents.py` | Eight specialist agents, orchestrator, collaboration, verification |
| §VI | `ai/memory/knowledge_graph.py` | Institutional memory: knowledge, decisions, lessons, contradictions |
| §VII | `ai/learning/finetune_pipeline.py` | LoRA/QLoRA pipeline: curation, gates, governed promotion |
| §VIII | `ai/learning/experience.py` | Outcomes, lessons, playbooks, feedback capture |
| §IX | `ai/security/blueteam.py` | Defensive posture and governed remediation |
| §X | `ai/core/world_model.py` | Beliefs with confidence and freshness |
| §XI | `ai/learning/capability_evolution.py` | Gap-driven, owner-approved capability growth |
| §XII | `ai/core/unified_intelligence.py` | The cycle that connects all of the above |
| — | `api/ai_os.py` | Read-only operator surface, superadmin |
| — | `ai/core/demo_operating_system.py` | Runnable end-to-end demonstration |

**Owner decisions honoured:** custom orchestration extending existing
components (not LangGraph/CrewAI); full fine-tuning pipeline structure
with GPU training gated; NetworkX embedded graph; all eight agents.

---

## See it work

```bash
python -m ai.core.demo_operating_system
```

Walk through all ten stages. Nothing is mocked into looking better than
it is — when no model is attached, the agents say so in their own output.

---

## §V — The agent network

Eight agents, one authority.

| Role | Department | Authority |
|---|---|---|
| `orchestrator` | — (cross-departmental) | **Authorises only** |
| `research` | `research_intelligence` | advisory |
| `engineering` | `platform_engineering` | advisory |
| `ai_ml` | `platform_engineering` | advisory |
| `security` | `redteam` | advisory |
| `trading` | `markets_execution` | advisory |
| `verification` | — (governance) | advisory, never acts |
| `memory` | `memory_ops` | advisory |

Agents are bound to departments that already exist. This adds planning,
collaboration and verification **on top of** the department system rather
than creating a second one that would drift from it.

### Authority boundaries are enforced, not documented

`AgentToolBridge` sits between an agent and the existing `ToolBus`:

```python
engine.agent_tool(AgentRole.RESEARCH, "place_order", operator="dev")
# {'allowed': False, 'boundary': 'agent',
#  'reason': "agent 'research' may not request 'place_order'"}
```

Two gates, and the agent layer is the narrower one. A role-level allowlist
means a research agent cannot reach an order-placement tool even if the
operator could. A refusal is returned as a finding, not raised as an
exception — an agent hitting its boundary is information worth recording.

### Offline mode is labelled, not disguised

With no model attached, an agent still produces correctly-shaped findings,
and says plainly what they are:

```
- TASK ACCEPTED by Research Agent: investigate gold
- NO MODEL ATTACHED: findings below are structural, not reasoned.
- No relevant institutional knowledge found for this task.
- Recommended: attach a local model via set_generate_fn()
```

`AgentResult.grounded` is `False` in that case. The failure mode this
prevents is the expensive one: an operator unable to distinguish reasoned
findings from generated prose.

---

## §VI — Institutional memory

NetworkX embedded graph, persisted to JSON. Node types: `knowledge`,
`decision`, `lesson`, `entity`, `mission`. Relations include `contradicts`,
tracked explicitly because a system that silently averages two conflicting
facts is worse than one that reports the conflict.

`KnowledgeRetriever` grounds agents in accumulated knowledge. This is the
mechanism behind the whole promise: mission N+1 starts better informed
than mission N.

Only *verified* knowledge becomes training data. Unverified mission output
yields zero examples — by design, not by omission.

---

## §VII — Model specialisation

Full LoRA/QLoRA pipeline. What runs where:

| Stage | Runs in sandbox | Gate |
|---|---|---|
| Dataset curation | ✅ | provenance on every example |
| Quality validation | ✅ | ≥10 examples, ≥80% verified |
| Script generation | ✅ | compiles for 4-bit, 8-bit, none |
| Training | ❌ GPU required | — |
| Evaluation | ✅ | accuracy, faithfulness, hallucination, regression |
| Promotion | ❌ | **owner approval, always** |

```python
report = pipe.evaluate_adapter(job, {"accuracy": 0.86, ...})
# passed=True
pipe.promote_adapter(job, owner_approved=False)  # False — always
pipe.promote_adapter(job, owner_approved=True)   # True
```

There is no code path that promotes an adapter without a human.

---

## §IX — Blue-team

Defensive counterpart to the existing red-team:

- **Surface** — endpoints, tools, agents, credential stores, with risk scoring
- **Controls** — assessed by category with evidence and named gaps
- **Coverage** — measured, not asserted
- **Remediation** — `proposed → approved → applied → verified`

A remediation whose verification fails returns to `APPROVED` with the
failure note. "Applied" is never treated as "fixed"; those are different
claims and conflating them is how a control plane reports green while
broken.

---

## §X — World model

Every belief carries confidence, source and freshness.

```python
engine.world.set_market("BTCUSD", 96000.0, is_synthetic=True)
engine.world.consistency_check()
# ['Synthetic market data in use for: BTCUSD']
```

The engine boots with `live_trading` and `model_training` recorded as
**unavailable**, and `consistency_check()` raises an issue if either is
ever marked available. Stale beliefs are listed for revalidation instead
of being quietly trusted.

---

## §XI — Capability evolution

```
gap → proposal → [approval] → built (PROTOTYPED) → evidence → ESTABLISHED
```

Two invariants, both tested:

1. Proposing a capability registers nothing.
2. A built capability starts at `PROTOTYPED`. Reaching `ESTABLISHED`
   requires ≥0.8 reliability over real uses *and* recorded approval.

An engine that can promote its own capabilities is an engine that
escalates. This one cannot.

---

## §XII — The cycle

```python
from ai.core.unified_intelligence import UnifiedIntelligenceEngine

engine = UnifiedIntelligenceEngine(knowledge_path=".hopefx/knowledge.json")
result = engine.run_mission(
    "Assess whether risk limits are adequate for current XAUUSD volatility",
    objective="Produce findings; change nothing",
)
```

```
mission
  → world model (what do we believe? what's stale?)
  → orchestrator plans, allocates to specialists
  → agents work, bridged through the governed tool bus
  → verification challenges the findings
  → outcome recorded, lessons extracted
  → knowledge graph updated
  → capability gaps noted
  → approval requests raised where needed
```

`MissionResult` carries `findings`, `recommendations`, `verification`,
`knowledge_added`, `gaps_noted`, `issues` and `approval_required`.

---

## Operator surface

Ten read-only endpoints under `/api/v1/ai-os`, all **superadmin** — the
knowledge graph is cross-operator, and there is no per-trader view of it
that is not a lie by omission.

| Endpoint | Shows |
|---|---|
| `/status` | Everything, panel by panel |
| `/agents` | Eight agents, departments, who holds authority |
| `/knowledge` | Nodes, stats, contradictions |
| `/missions` | Recent missions and outcomes |
| `/missions/{m}/collaboration` | Who asked whom for what |
| `/world-model` | Beliefs, freshness, synthetic flags |
| `/blue-team` | Coverage, controls, remediation |
| `/capabilities` | Inventory, gaps, pending proposals |
| `/learning` | Outcomes, lessons, playbooks |
| `/fine-tuning` | Jobs and gate thresholds |

Each section degrades independently: a failing subsystem reports its own
error instead of blanking the page. A dashboard that 500s tells you
nothing about the nine panels that work.

### The operator panel

`frontend/src/components/ai/AiOperatingSystemPanel.tsx`, on the AI Core
Overview tab. It is read-only and it refuses to flatter:

- **Authority is shown, not implied.** If more than the orchestrator were
  ever marked as holding execution authority, the panel turns red and says
  so, rather than rendering a tidy list of eight peers.
- **Prototyped is not available.** With eight capabilities declared and
  none established, the panel says *"Nothing is established yet, and that
  is the intended state"* and explains the threshold. A bare count of 8
  would read as 8 working.
- **Approval is a queue, not a button.** Requests the engine raised are
  listed, with the sentence *"This panel cannot approve any of these."*
  There is no control here that could.
- **A failed section says which section failed.** Each card fails alone.

14 tests in `src/test/ai_operating_system_panel.test.tsx`.

---

## Tests

| File | Tests | Covers |
|---|---|---|
| `test_multi_agent.py` | 46 | §V agents, boundaries, collaboration, grounding |
| `test_knowledge_graph.py` | 33 | §VI graph, contradictions, retrieval |
| `test_learning_engine.py` | 52 | §VII pipeline, §VIII experience |
| `test_blueteam_worldmodel.py` | 43 | §IX defence, §X beliefs |
| `test_unified_intelligence.py` | 53 | §XI evolution, §XII engine |
| `test_ai_os_api.py` | 33 | API auth, shape, degradation |
| `test_ollama_body_size_ceiling.py` | 11 | the chat-400 regression |
| **Backend total** | **271** | **all passing** |
| `ai_operating_system_panel.test.tsx` | 14 | panel: authority, false-availability, degradation |

---

## Dependencies added

`networkx` (graph), `transformers` + `peft` + `trl` + `datasets` (training
pipeline, imported only when generating or running a training script),
`hypothesis` (pre-existing property tests were failing to collect).

All installed with `pip install --break-system-packages`.

---

## What is deliberately not done

- **No live trading.** Disabled at every layer; recommendations that
  suggest enabling it become approval requests.
- **No autonomous model promotion.** Requires `owner_approved=True`.
- **No training run.** Needs a GPU; the pipeline is complete and gated.
- **No automatic capability grant.** Proposals grant nothing.
- **No remediation applied.** Blue-team proposes; approval applies.
- **No fabricated data.** Offline mode says it is offline.
