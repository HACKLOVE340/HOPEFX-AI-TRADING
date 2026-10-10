# AI Core Defensive Intelligence Wiring Evidence — 2026-10-10

## Scope

The defensive intelligence capability is wired into the existing HOPEFX AI Core route. No second application or standalone security page was added.

- **Hub entry:** `/ai` → existing AI hub card/navigation
- **Primary route:** `/ai-core`
- **Backend read surface:** `GET /api/ai-core/defensive-intelligence`
- **Existing surfaces preserved:** Presence, Workbench, Overview, Model chain, Spend, Calls, Governance
- **Viewer boundary:** existing `_VIEWER_ROLE = "admin"`; the policy row is `ai_core_defensive_intelligence`
- **Frontend query key:** `['ai-core', 'defensive-intelligence']`

## What is now wired

1. **Live evidence envelope** composes existing telemetry, capability registry, and readiness owners. It returns measured, degraded, or unmeasured state without treating unknown as healthy.
2. **Detector/readiness panel** shows registry verification, reachability unknowns, detector state, provenance source, freshness, confidence, and explicit unmeasured reasons.
3. **Bounded agent trace** makes Perception → World model → Planner → Executor → Memory visible. The executor is described as review-task context only; external execution is refused.
4. **Defensive context library** keeps MITRE ATT&CK, NIST CSF 2.0, OWASP defensive guidance, and Diamond Model material inside the AI Core workspace as defensive review vocabulary linked to guarded existing routes.
5. **Existing route and role wiring** remains the source of reachability. No new sidebar route, unguarded API, model promotion control, broker action, command execution path, or external-target control was added.

## Data boundaries

- Provider credentials and keys remain server-side booleans/reachability only.
- Prompt text remains excluded; existing call records expose digests only.
- The new route is GET-only and participates in the existing read-only router invariant.
- `agent.external_execution` is explicitly `refused` and `decisions.side_effects` is `none`.
- Drift and calibration are returned as `unmeasured` until an owning subsystem provides real measurements.
- Production usefulness, live drift, and calibration remain explicitly unverified rather than claimed.

## Evidence run

- `uv run pytest tests/unit/test_ai_core_surface.py tests/unit/test_ai_core_defensive_intelligence.py -q` — **52 passed**
- `cd frontend && npx vitest run src/test/ai_core_defensive_panels.test.tsx src/test/ai_core_page.test.tsx src/test/ai_core_opens_on_presence.test.tsx src/test/durability_is_shown.test.tsx` — **20 passed**
- `cd frontend && npx vitest run src/test/bounded_agent_trace.test.tsx src/test/ai_core_page.test.tsx` — **14 passed**
- `cd frontend && npm run typecheck` — **passed**
- `python -m compileall -q api/ai_core.py ai/policy/roles.py` — **passed**
- `git diff --check` — **passed**

## Residuals

This change does not claim live production detector quality, multi-worker durability beyond the existing store evidence, or model promotion readiness. Those remain owner-controlled and separately gated by the existing evaluation and safe-agent workflows.
