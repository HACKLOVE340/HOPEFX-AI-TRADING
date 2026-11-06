# 0055. The sweep answers, and it survives the restart

- Status: accepted
- Date: 2026-11-06
- Requires: 0054 (governed tasks, streamed)
- Reads: the owner's capability inventory (2026-10-17) — restore/recovery
  must not be assumed; truthful state reporting everywhere.

## Context

0054 left two honest gaps. The panel could sweep platform health but not
the operator's actual question in a no-model deployment — *which model
route exists and why is each down*. And "restore" was only within a
session: a finished task died with the process.

## Options considered

- **Synthesize a model-route answer in the panel.** Rejected: the frontend
  never invents measurements.
- **Persist every step write.** Chatty for three-step tasks and pointless —
  only finished tasks are history.
- **`system_ops.model_serving` + `system_ops.service_health` as a second
  sweep; finished tasks under one bounded key in the platform database.**
  Accepted.

## Decision

- **`model_route_sweep`** joins the allowlist: the model-serving pointer
  read (which model is promoted, its state, the promotion-gate arithmetic
  behind it) and the service-health chain (the neural engine's providers).
  Both read-only, both local — the operator's model question gets a
  measured answer, not a shrug.
- **Finished tasks persist** in the platform database under one bounded key
  (`ai_core.governed_tasks.history`, 64 tasks, oldest evicted), following
  the review-store pattern. `GET /tasks` merges the durable tail with the
  live registry, live wins on id; a fresh process restores from the
  database alone. A database failure degrades to the in-process history —
  the task is never lost to the operator, and nothing claims a write that
  did not happen. The record's storage sentence says the truth in both
  directions: finished tasks persist; a task in flight when the process
  ends is gone.
- **The completion announcement**: the newest terminal task is spoken as
  one measured sentence in the panel's own `role=status` region — counts
  answered/refused/failed, never a bare "done". Scoped to task completions
  deliberately: a second region announcing the *same* message as the
  presence would interleave (a11yLiveRegion's rule); a different stream
  with its own scope does not.

## Consequences

- Restart is survivable for history, and the live API proves it: create,
  kill the backend, start it, `GET` the task — still there.
- The panel now answers the two questions this deployment actually raises:
  "what is broken" and "which model route would answer me".

## Evidence

```bash
.venv/bin/python -m pytest tests/unit/test_ai_core_tasks.py -q   # 13/13
cd frontend && npx vitest run src/test/ai_task_panel.test.tsx     # 8/8
```
