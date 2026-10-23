# AI Core capability reachability: what was measured, and what is still unknown

**Date:** 23 October 2026. **Source of the numbers:** `ai.hub.capabilities.readiness_report()` on this branch. The panel reads the same values through `api/ai_core.py`.

## What changed

- The registry had 233 live capabilities, and only 7 had a `consumer_evidence` locator. The other 226 showed reachability `unknown`.
- `scripts/ai_core_discover_consumers.py` now finds a production consumer for each capability by static import analysis. A consumer is a non-test file that imports the capability's implementation. A package `__init__.py` re-export does not count. Frontend consumers are TS/TSX files under `frontend/src` (excluding tests) that import the module and, when named, use the attribute.
- The mapping is recorded in `ai/hub/capabilities.py` as `_DISCOVERED_CONSUMERS`. The explicit `consumer_evidence` values still take precedence.
- `tests/unit/test_capability_consumers.py` checks every recorded consumer: the file exists, it is not a test or a re-export, and it really imports the implementation.

## Result

| Reachability | Count |
|---|---|
| `pass` (a production module statically references it) | 147 |
| `unknown` (no production reference found) | 86 |
| Implementation `pass` | 233 of 233 |
| Registry discrepancies | 0 |

## What `pass` does and does not mean

`pass` means a production module **imports** the implementation. It does not mean the code runs in production. Nothing in the repository measures runtime serving yet, so the detector rows now show `served: false` with the reason *"statically referenced by a production module; runtime serving is not measured"*. The proof classes in the panel stay as they were: the runtime class is still empty. Treat `pass` as "wired in the code", not "proven live".

## The 86 unknown capabilities

These have an implementation, but no production module imports it. Each needs one of two decisions: wire it into a production path, or stop calling it live.

- **modes** (9): `modes.registry`, `modes.market_analyst`, `modes.research_scientist`, `modes.engineering`, `modes.teaching`, `modes.executive_briefing`, `modes.mission_control`, `modes.minimal_focus`, `modes.child_simple`
- **improve** (7): `improve.vault`, `improve.path_before_content`, `improve.code_walker`, `improve.finding_to_proposal`, `improve.always_awake`, `improve.honest_cycle_report`, `improve.patch_generator`
- **voice** (6), **bus** (5), **parallel** (5), **memory** (5), **core** (4), **trading** (4), **telemetry** (4), **presence** (3), **workspace** (3), **input** (3), **sec** (3), **perf** (3), **load** (2), **debate** (2), **legacy** (2), **vision** (1), **monitor** (1), **viz** (1), **ui** (1)
- **arch** (6): `arch.layer_a.presence`, `arch.layer_b.intelligence`, `arch.layer_c.workforce`, `arch.layer_d.environment`, `arch.discovery_is_not_capability`, `arch.platform_context_reaches_the_planner`
- **a11y** (6): `a11y.screen_reader`, `a11y.reduced_motion`, `a11y.responsive`, `a11y.touch_and_mouse`, `a11y.contrast_measured`, `a11y.contract_enforced`

The full id list is in the registry and in `readiness_report()`.

Some of these are possibly stale. `legacy.neural_engine` and `legacy.sleep_monitor` are both claimed `live`, and nothing in production imports them. They are the first candidates to review.

## Still unmeasured on the panel

- **Detector drift and calibration.** Every row shows `unmeasured`. Measuring them needs live traffic and owner measurements.
- **Accessibility detectors.** The panel's `a11y` rows are reachable through frontend consumers now. Their `drift` and `calibration` remain `unmeasured`, because nothing feeds them a measurement. A CI run would have to publish one.
- **GPU.** `pynvml` is installed, but the NVML driver library is not present in this sandbox. This is an environment limit. It is not fixed by code.
