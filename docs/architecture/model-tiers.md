# Model tiers (S < M < L < XL)

Status: design plus unit-tested code, additive. **L and XL are registered and
fully built but are NOT run**: nothing here downloads, trains or loads a model,
and nothing in the chat or trading path imports it (`ai/gateway/chain.py`, risk,
staleness, drift and kill-switch behaviour are unchanged). Evidence is unit
tests with fake hardware reports and toy stand-ins only.

| Module | Role |
|---|---|
| `ai/gateway/tiers.py` | `ModelTier`, `TierModel`, `TierRegistry`: ordering, recorded transitions, `record_eval` |
| `ai/gateway/hardware.py` | `HostReport`, `host_satisfies`, `detect_host` (injectable probe; real probe reads `nvidia-smi` if present, never raises) |
| `ai/gateway/tier_router.py` | `choose_tier`, `escalate`: cheapest measured tier the host can serve, else an explicit refusal |
| `ai/gateway/gpu_launcher.py` | `GpuLauncher.tick(host)`: emits launch intents for approved jobs, executes nothing |

## States

`registered -> servable -> active`, and `retired` from any state. `retired` is
terminal; nothing is deleted. Every transition needs a reason and an approver
different from the proposer, and is appended to `TierRegistry.audit`. A model
enters as `registered` with `measured` empty.

## Routing

`measured` is filled only by `record_eval` with a named source; it is never typed
in. `choose_tier` skips a model that is unmeasured for the task, below the bar,
needs hardware the host lacks, or is not `servable`/`active`, and records each
reason (an L/XL skipped on a CPU-only host says why). It returns the cheapest
remaining tier (higher version first within a tier), or a refusal with reasons;
it never falls back to a lesser model. `escalate` returns the next eligible
higher tier when a small tier's confidence is low (non-finite counts as low).

## Launching

A host reporting a sufficient GPU makes an L/XL model launchable, not live: the
launcher still needs `TIER_LAUNCHER_ENABLED` exactly `true` (default off), an
approved job (approver differs from proposer, plan digest, finite positive
budget cap) and a `registered`/`servable` model that fits the host. The result
is a `LaunchIntent` record; nothing is executed. Serving still requires the
`servable` transition and an eval.

Tests: `pytest --noconftest tests/unit/test_model_tiers.py`
