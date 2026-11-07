# 0037. The AI surface is scoped to what runs, and built in the order the owner set

- Status: accepted
- Date: 2026-11-04

## Context

`AI-SCOPE` held four questions that the spec asked and engineering could not
answer for the owner: which departments go into the Figma rebuild, how large a
local model may be, whether the customisable-settings list returns, and in what
order the five unbuilt AI Core pieces are attempted. They had sat open since
2026-09-04 because each of them is a scope decision, and defaulting one would
have been engineering quietly choosing what the product is.

Three of the four were blocked on facts nobody had: the design list on which
departments actually work, the model size on the machine's real RAM and VRAM,
and the settings question on whether anything enforces the settings it offers.
The fourth — build order — was open only because nobody had ranked the pieces.

The five pieces named in §12 item 1 are all built, and the plan says so at a
commit each: Task 7 the gateway, Task 8 the guardrails, Task 9 the MCP tool bus
(`ToolBus.invoke` is what gave `enforce_agent_action` its first production
caller), Task 11 the evals gate, Task 12 the response cache
(`docs/audit/plans/2026-09-05-ai-core.md`). That changes what the sequencing
question is. It is no longer "which of these do we build first" — the answer
would be the past — but "in what order may they be extended", which is the
question every later change actually asks.

## Options considered

- **Draw the six Business Operations names and build the surface against them.**
  Costs: the draft names go into a design file that is expensive to iterate on
  (Starter-plan rate limit), and the drawing asserts six departments of which
  three have no loop at all — `marketing_content`, `legal`, `social_comms`
  (0/6 handlers). A label with nothing behind it is a promise, and the Figma
  file is out of date already.
- **Draw only the departments that run.** Costs: the surface has nine tiles
  today, not eighteen, and the outer ring of the orbit diagram is mostly empty.
  The diagram then has to be redrawn when a department gains its loop, which is
  cheaper than redrawing it after it ships wrong.
- **Lock a local model size now** (7B–8B, per §8's table). Costs: the size that
  fits depends on RAM/VRAM nobody has measured; an oversized local model does not
  degrade, it fails to load or swaps the box to a standstill.
- **Infer the provider until the machine is known.** Costs: inference can be
  wrong on a box with no local model and no key, and the fallback has to refuse
  rather than pretend.
- **Return the customisable settings to scope** (theme, department visibility,
  notification thresholds, default autonomy per department). Costs: four
  preferences that are unenforced today become four settings that only look
  enforced; the per-action autonomy dial already exists and is the one that
  changes behaviour.
- **Keep settings out of v1** with the autonomy dial excepted. Costs: a small
  number of users will ask for a dark/light switch and get a no.
- **Extend them in the order the spec lists them** (Gateway, MCP bus, cache,
  guardrails, evals). Costs: puts the two safety pieces last and the acting
  surface before the thing that decides what it may do, which is the order the
  build happened to take rather than the order the pipeline runs in.
- **Extend them in pipeline order** (gateway, guardrails, evals, cache, bus).
  Costs: it is slower to show a new capability, because nothing is demonstrative
  until the pieces in front of it exist.

## Decision

The owner settled all four on 2026-11-04:

- **(a) Only the departments that run are drawn.** `ai/departments/__init__.py`
  derives each department's `state` from its handlers — `running` when every
  declared action has one, `partial` when some do, `planned` when none do — and
  `running_departments()` is the set a surface may draw. `status` stays as the
  sentence somebody wrote; the two disagreeing is the point (`design` reads
  "draft-only" and is `partial`, because one of six actions has a handler). No
  six names are locked and the Figma rebuild waits.
- **(b) Provider inference until the machine is known.** `LOCAL_MODEL_TIER` stays
  unset; the selector infers, and `scripts/vps_capability_report.py` on the box
  that runs the app is what will lock a size.
- **(c) Customisable settings stay out of v1** — no theme toggle, no department
  visibility, no notification thresholds, no default-autonomy-per-department. The
  per-action autonomy dial stays, because it is enforced at the tool bus tier and
  the others are not.
- **(d) Gateway → guardrails → evals → cache → MCP tool bus**, as the order in
  which the pipeline runs and therefore the order in which it may be extended: a
  new model route meets the gateway first, the guardrails wrap it before the evals
  score it, the evals decide what may be cached, and the tool bus — the only one
  of the five that can act — gains capability last.

## Consequences

Easier: the surface can be drawn from a measurement instead of a list, and a
department that loses its last handler goes `planned` without anybody editing a
label. The order puts the two pieces that constrain model behaviour before the
cache that would memorise it, and the acting surface last — a capability added to
the bus before the guardrails knows about it is a faster route around them.

Harder: the outer ring is nearly empty in the drawing, and the nine running
departments are mostly Trading Core plus `assistant`, `voice_interface`,
`notification_ops`. A Business Operations department appearing on a dashboard
before it has a loop is now a test failure rather than a design choice, and the
owner has said no to four settings that a demo would otherwise show.

Not decided here: image generation (§12 item 5) stays blocked on (b), because a
self-hosted SDXL is a GPU question and the GPU question is the machine question.

## Evidence

Re-run these; the numbers below are as measured on 2026-11-04, not carried
forward:

```
.venv/bin/python -c "
from ai.departments import DEPARTMENTS, running_departments
d = list(DEPARTMENTS.values())
print(len(d), 'departments',
      sum(len(x.actions) for x in d), 'declared',
      sum(x.actions_implemented for x in d), 'implemented',
      len(running_departments()), 'running')"
# 18 departments 79 declared 49 implemented 9 running

.venv/bin/python -m pytest tests/unit/test_departments_say_which_are_running.py -q
# 11 passed
```

Running (9): `research_intelligence`, `news_intelligence`, `voice_interface`,
`notification_ops`, `data_ops`, `system_ops`, `vision_ops`, `memory_ops`,
`assistant`. Partial (8): `markets_execution` 4/6, `risk_compliance` 2/4,
`platform_engineering` 4/5, `design` 1/6, `marketing_content` 1/6,
`corporate_finance` 5/6, `legal` 1/6, `client_operations` 3/6. Planned (1):
`social_comms` 0/6.

The 79/49 pair replaces an earlier hand-count of 97/67 in the working notes; the
derived figure is the one to quote, because it is the one a test re-measures.
