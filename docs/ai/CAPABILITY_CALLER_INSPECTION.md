# Capability caller inspection (backlog section 2)

Source: `python scripts/backlog_report.py`, section 2, measured 2026-10-25.
The screen flagged 23 live capabilities with "no production caller beyond their
own definition". It is a screen, not a verdict: symbol matching misses aliases and
dynamic lookup. This record gives each row a verdict, and says what was checked.

Method: for each row, find the module that holds the symbol, list its non-test
importers in production, and follow the chain to a route or entry point.

## Reached (verified by following the chain)

| Row | Symbol | Chain |
|---|---|---|
| perf.bounded_concurrency | `DEFAULT_MAX_CONCURRENT` | read by the runner's env parser inside `get_runner()`; `get_runner()` is called from `api/safe_agent_platform.py` and `api/ai_core.py` |
| parallel.long_running | `RedisJobStore` | `get_runner()` calls `build_from_env()` (`ai/jobs/runner.py`), which returns `RedisJobStore` |
| memory.user_controls | `ForgetResult` | returned by `governance.forget()`, which `api/ai_memory.py:157` calls |
| debate.no_forced_consensus | `DECISIVE_RATIO` | used inside `ai/debate/session.py`; that module is imported by `api/safe_agent_platform.py` and `ai/agent/orchestrator.py` |

## Improve loop: corrected verdict, and what was wired

**Correction (2026-10-25).** The first pass said `ai/improve/cycle.py:run_cycle` had
no production caller. That was wrong. The chain is:

`core/startup_factories.py` registers `init_ai_improvement_cycle` (line ~3846)
→ `cycle.run_forever` → `cycle.run_cycle`.

The loop is gated by `AI_IMPROVE_CYCLE_HOURS`, which is off unless set to a positive
number. So the code is reached, behind a switch that is off by default. The first
screen missed it because the call goes through a startup-factory registration, not a
direct import. That is a limit of the screen, and it is recorded here.

What was missing was operator control. The owner's decision (2026-10-25) was to wire
the loop, not delete it. Wired now:

- `api/admin_improve.py`: `GET /api/admin/improve/status`, `POST /api/admin/improve/run-once`,
  `POST /api/admin/improve/halt`. Superadmin with 2FA. Writes are audited. Halt fails
  closed with 503 when Redis is down. Tests: `tests/unit/test_admin_improve_route.py` (8).
- Gate evidence: `improve_operator_halt_fails_closed` in `docs/GATE_EVIDENCE.toml`, with
  an injection verified on a copied tree (fail-open halt and missing audit both fail).
- `frontend/src/pages/superadmin/ImproveSection.tsx`, `ImproveRoom3D.tsx`, and the pure
  model `improveRoom.ts`, mounted as the superadmin tab "Self-Improvement". The 3D room
  draws each loop section as a block. The list beside it carries the same numbers.
  An unrun cycle is drawn as "not run", never as zero. Tests: `superadmin_improve_room.test.ts` (7).

Still open, and stated plainly: the loop still does not run unless the owner sets
`AI_IMPROVE_CYCLE_HOURS`. This change does not turn it on. The 3D room is a picture of
the last cycle run from this page; it has no persistent history yet.

## Frontend trace (17 rows, re-traced 2026-10-25 after wiring)

Tool: `scripts/frontend_reachability.py --from-capabilities`. It builds the import
graph of `frontend/src` from `main.tsx` (373 sources; **371 reachable**, 2 not).
For each row it checks whether the symbol is used by a declaration that is itself
reachable. Comments are stripped before counting, and a declaration's own name does
not count as a use.

Limits, stated plainly: the graph follows static imports only (`React.lazy` targets
are followed as imports). The "used in reached code" check is a regex and
name-closure approximation over top-level declarations. It shows static
reachability, **not** that a user can see the code render. Each reached row still
needs a render test before it is called live.

| Row | Symbol | Verdict now | Basis |
|---|---|---|---|
| load.background_collapse | `COLLAPSE_ABOVE` | reached (static) | used by `place` in `hub/layout.ts` |
| voice.pronunciation | `PRONUNCIATIONS` | reached (static) | used by `pronounce` in `hub/pronunciation.ts` |
| voice.preferences | `clampPreferences` | **reached (static), wired** | `readVoicePreferences` in `hub/voicePrefs.ts`, read by `useVoice` when it speaks. Test: `hub_voice_prefs_storage.test.ts` |
| ui.accessibility | `PanelA11y` | reached (static) | used by `PanelDescriptor` and `describePanel` in `hub/panelSchema.ts` |
| a11y.screen_reader | `LiveRegionRegistry` | reached (static) | used by `liveRegions` in `hub/a11yLiveRegion.ts` |
| a11y.responsive | `breakpointFor` | **reached, wired** | `capacityFor` in `hub/history.ts` (replaces a literal `640`/`1024`). Test: `hub_history.test.ts` |
| a11y.contrast_measured | `contrastRatio` | **reached, wired** | `meetsContrast` in `surfacePalette` (`hub/a11yContrast.ts`) measures each role against the panel. Test: `hub_palette_contrast_guard.test.ts` |
| modes.* (six mode ids) | mode ids | reached (static) | in `MODES`, `ModeId`, `readMode` in `hub/modes.ts`, which `PresencePanel.tsx` imports |
| presence.xr_abstraction | `selectRenderer` | **reached, wired** | `PresenceStage` decides whether to mount the 3D presence with `selectRenderer('webgl')`. The probe is `probeBrowserSupport`. WebGL is implemented (`AIHubThreeScene`, `LivePresence3D`). WebXR is still unimplemented and is never listed. Test: `hub_projection.test.ts` |
| workspace.surface_types | `RENDERED_KINDS` | **reached, wired** | `SurfaceView` decides drawability from it, and falls back to `representationFor` (§21) |
| workspace.priority_tiers | `SPAN_BY_PRIORITY` | reached (static) | used by `rawSpan` in `hub/layout.ts` |
| workspace.layouts | `LAYOUTS` | **reached, wired** | `PresencePanel` validates a saved named layout against it before restoring |

Totals now: 16 reached, 0 dead outright. `selectRenderer` is wired (see above). Of the
nine unreached modules, eight are wired (below). `hub/flag.ts` is no longer a gate: the
comment is corrected, and retiring or gating it is owner decision 6.

### Unreached frontend modules: what each one now does

| Module | Wired into | How it is reached |
|---|---|---|
| `hooks/useFetch.ts` | `pages/settings/PrivacySection.tsx` | the privacy load: abort on unmount, deadline, retry. Test: `privacy_section_load.test.tsx`; the gate test in `settings_load_gate.test.ts` now accepts `useFetch` |
| `hooks/useOptimistic.ts` | `pages/NotificationsPage.tsx` | delete, mark-read and mark-all-read apply at once and roll back on refusal. Test: `notifications_optimistic.test.tsx` |
| `hub/a11yMotion.ts` | `hub/PresenceStage.tsx` | `motionFor` takes the lower of the operator's reduced-motion setting and the frame budget. Before, the setting was ignored. |
| `hub/actionPolicy.ts` | `components/ai/GovernedActionPanel.tsx` | each action is tiered; read runs at once, a state change asks first, a job submit shows its quorum requirement. The server still enforces. **Guarded by `governed_action_asks_before_state_change` (GATE_EVIDENCE).** |
| `hub/flag.ts` | not wired | **open owner decision, see below** |
| `hub/listening.ts` | `hub/useListeningGate.ts`, used by `components/ai/PresencePanel.tsx` | the conversation's microphone goes through the gate. The gate closes the microphone when the tab hides or the window loses focus. **Guarded by `listening_gate_closes_the_microphone` (GATE_EVIDENCE).** |
| `hub/representation.ts` | `hub/SurfaceView.tsx` | a kind with no renderer is drawn as the kind its data suits, and the substitution is said aloud. Test: `hub_representation_wired.test.tsx` |
| `hub/voicePrefs.ts` | `hooks/useVoice.ts` | saved rate, pitch and voice, bounded and applied when speaking. Defaults 1.0 and 1.0, so unset means unchanged. |
| `hub/workspaceStore.ts` | `components/ai/PresencePanel.tsx` | the arrangement is saved after each change and restored on the next visit. A refusal or a dropped surface is said in the conversation. Test: `hub_workspace_restore.test.tsx` |

`vite-env.d.ts` is a type declaration and is not counted.

### Open owner decisions (frontend)

1. **`hub/flag.ts` — resolved in part.** The comment now says the page does not read the
   flag, and the Super Admin lands on Presence regardless (`ai_core_opens_on_presence.test.tsx`).
   Whether to gate on the flag or retire it is **owner decision 6** in
   `docs/ai/OWNER_DECISIONS_2026-10-25.md`. Recommended: retire it.
2. **`selectRenderer` / WebGL — resolved.** The table said no WebGL backend exists, but the
   presence renders with Three.js on WebGL. `RENDERERS` now marks WebGL implemented, and
   usable only when `probeBrowserSupport()` reports WebGL. `PresenceStage` asks
   `selectRenderer('webgl')` before mounting the 3D scene. This is the recommended option.

### Open: next steps

- Render tests exist for every wired module above. The static chain itself is still not a render proof.
- Owner decision 6 (`hub/flag.ts`: gate or retire). Items 1 and 2 are resolved as described above.

---

## 2026-11-03 — the readiness checker was wrong, and 21 rows were unreachable for the wrong reason

The AI Core readiness panel said 72 live capabilities had "no production consumer
registered". Re-reading each one against the code, the largest group was not a
wiring gap at all: it was a measurement gap.

**What the checker could not see.** `verify_one` / the consumer test accepted
exactly two import shapes — `import a.b.c` and `from a.b.c import symbol`. The
most common shape in this repository is a third:

```python
from ai.telemetry import neural      # imports ai.telemetry.neural
...
neural.neural_engine()               # reaches neural_engine
```

`imports_locator()` now resolves that form, requiring the symbol to be reached as
an attribute of the imported module. A member of the same family,
`consumer_holds()`, replaced "the file exists", which had been accepting
registered consumers that imported nothing.

**What it now refuses.** Comments, block comments and import clauses are stripped
before a symbol is looked for. Three rows were previously "reachable" through a
sentence in a doc-comment; they are not reachable, and one of them (modes.emergency,
vision.pointing) is genuinely used inside its own module and is registered as such
— defined **and** used, never a definition alone.

**Evidence corrections.** Four rows cited something that is not an implementation:

| Row | Was | Now |
|---|---|---|
| `presence.stage` | `frontend/src/index.css` | `frontend/src/hub/PresenceStage.tsx` |
| `presence.reduced_motion` | `frontend/src/index.css` | `frontend/src/hub/PresenceStage.tsx` |
| `input.landmark_adapter` | `frontend/src/test/hub_landmarks.test.ts` | `frontend/src/hub/landmarks.ts:landmarkStatus` |
| `ui.accessibility` | `panelSchema.ts:PanelA11y` (a type nothing imports) | `panelSchema.ts:PanelDescriptor`, consumed by `SurfaceView.tsx` |

`a11y.contract_enforced` is the one row whose implementation really is a test —
the contract is enforced by a source scan. It is left as it is, named below, and
downgrading it to `staged` is an owner decision about what the row claims.

**Result.** pass 161 → 182, unknown 72 → 47, `not_applicable` 4 (the §4 layer
roll-ups, which are derived by `layer_state()` and have no consumer of their own
by design — they were four rows of noise an operator could do nothing about).
**No production wiring was added in this pass.** The reachability was always
there; the panel could not see it. Writing it up as "21 capabilities wired" would
be the same F176 error pointing the other way.

**The 47 that remain unknown, and why each stays that way.** They fall into three
kinds, and none of them is fixed by adding a registration:

1. **Module-level behaviour with an internal symbol** (`modes.*` ×8, `layout`-level
   `workspace.priority_tiers`, `load.*`, `trading.*` via `ai/debate/__init__`).
   Production reaches the module through an accessor — `resolveMode`, `place` —
   and never names the table the capability cites. Closing these means either
   re-citing evidence at the accessor (what `modes.registry` now does) or
   accepting that a data table has no consumer of its own.
2. **Reached through a chain, not an import** (`perf.bounded_concurrency`,
   `parallel.long_running`, `memory.user_controls`, `debate.no_forced_consensus`,
   and the `improve.*` tail). The chains are written down above and in
   `MASTER_OUTSTANDING.md`; a static import check cannot walk them, and loosening
   it until it can would make it meaningless.
3. **Genuinely not imported by production** (`memory.knowledge_graph`,
   `sec.execution_controls`, `improve.patch_generator`, `a11y.contract_enforced`,
   and the `modes.*` individual ids). These are the real candidates for either
   wiring or a downgrade to `staged`, and both are decisions about claims rather
   than code.

---

## Pass 3 (2026-11-03) — the residual 47, closed

**Result: 233 rows — 229 `pass`, 4 `not_applicable`, 0 `unknown`, 0 `fail`.**
No row changed its declared state, no row was downgraded to `staged`, and no
check was relaxed. The three "kinds" in the section above were real, and each
was closed by a different means. This section supersedes that list.

### 1. The citation named the implementation instead of the entry point (36 rows)

Production was reaching these capabilities all along; the row cited a table, a
constant, or a class that the entry point uses rather than the function the
production module imports. Re-cited to the symbol the consumer actually names —
verified by AST import in the consumer file, not by reading a comment.

| Row | Now cites | Consumer |
|---|---|---|
| `core.no_false_completion`, `parallel.foreground` | `ai.jobs.runner:get_runner` | `api/ai_core.py` |
| `bus.cancellation` | `ai.jobs.runner:get_runner` | `api/safe_agent_platform.py` |
| `perf.bounded_concurrency` | `ai.jobs.runner:QueueFull` | `ai/jobs/priority.py` |
| `parallel.failure_isolation` | `ai.jobs.isolation:run_isolated` | `ai/jobs/runner.py` |
| `telemetry.queue_depth` | `ai.jobs.progress:publish` | `api/safe_agent_platform.py` |
| `parallel.long_running` | `ai.jobs.store:build_from_env` | `ai/jobs/runner.py` |
| `perf.no_runaway_delegation` | `ai.jobs.lineage:get_ledger` | `ai/jobs/isolation.py` |
| `debate.no_forced_consensus` | `ai.debate.session:debate` | `ai/agent/orchestrator.py` |
| `monitor.quiet_hours` | `ai.notify.policy:decide` | `ai/departments/notification_ops.py` |
| `memory.episodic` | `ai.notify.service:handle_observation` | `ai/awareness/watchers.py` |
| `memory.knowledge_graph` | `ai.memory.graph:edge_count` | `ai/memory/governance.py` |
| `memory.user_controls` | `ai.memory.governance:forget` | `api/ai_memory.py` |
| `sec.secrets` | `ai.guardrails.output:scan_output` | `ai/gateway/client.py` |
| `perf.latency_measurement` | `ai.gateway.audit:record_high_impact_call` | `ai/gateway/client.py` |
| `improve.vault` | `ai.vault.protected:review` | `ai/improve/proposal.py` |
| `improve.patch_generator` | `ai.improve.patcher:build_patcher` | `core/startup_factories.py` |
| `trading.broker_status` | `execution.oms:OrderLifecycleManager` | `hopefx_engine.py` |
| `workspace.priority_tiers`, `load.background_collapse` | `hub/layout.ts:place` | `hub/PresenceStage.tsx` |
| `load.cross_surface_summary` | `hub/summary.ts:summarise` | `components/ai/PresencePanel.tsx` |
| `workspace.surface_types` | `hub/SurfaceView.tsx:SurfaceView` | `hub/PresenceStage.tsx` |
| `voice.pronunciation` | `hub/pronunciation.ts:pronounce` | `hooks/useVoice.ts` |
| `voice.preferences` | `hub/voicePrefs.ts:readVoicePreferences` | `hooks/useVoice.ts` |
| `a11y.contrast_measured` | `hub/a11yContrast.ts:surfacePalette` | `hub/SurfaceView.tsx` |
| `a11y.screen_reader` | `hub/a11yLiveRegion.ts:liveRegions` | `hub/PresenceCore.tsx` |
| `modes.*` (8 ids) | `hub/modes.ts:readMode` | `components/ai/PresencePanel.tsx` |
| `a11y.touch_and_mouse` | `SurfaceView.tsx:affordanceVisibility` | self-reached (defined and used) |
| `improve.honest_cycle_report` | `ai.improve.cycle:CycleReport` | self-reached (defined and used) |

`a11y.touch_and_mouse` and `improve.honest_cycle_report` are the two that were
already reached inside their own module; their old citations named a symbol the
self-reach rule does not measure.

### 2. Two checker blind spots, fixed by reading the code

Neither is a relaxation; both are the checker failing to read an import form
that is ordinary in this repository.

* **Relative imports.** `from .runner import TERMINAL_STATES` in `ai/jobs/store.py`
  is a consumer of `ai.jobs.runner`. `imports_locator()` now resolves
  (`_package_of`, `_resolve_relative`).
* **One package re-export hop.** `ai/debate/__init__.py` re-exports
  `analyse_trade` from `ai.debate.trade`, and callers import it from the package
  root — the normal way a Python package presents its API. `_reexports()` follows
  exactly one hop. It cannot make anything reachable by definition: the `__init__`
  must re-export the symbol from the module the row cites, and depth is capped at
  one so a cycle cannot chain.
* **Route registration.** A handler reached only by `@router.post(...)` is not
  called by name anywhere. `_self_reach()` now accepts a function that carries a
  router-method decorator, and only that — `@property`, `@staticmethod` and a
  plain decorator are not consumers. `vision_interpret` has served
  `POST /vision/interpret` since D6 and was reported as dead code because nothing
  in its module wrote its name twice.

### 3. Ten rows that genuinely had no production caller — wired, not relabelled

| Row | What was built | Consumer |
|---|---|---|
| `sec.execution_controls` | `shadow_place_order` / `shadow_cancel_order` department tools over `ai/execution_shadow` (imports no broker, no OMS) | `ai/departments/markets_execution.py` |
| `core.adaptive_depth` | `POST /api/safe-platform/supervisor/trade-argument` renders the analysis at a caller-chosen `explain` register; an unknown register is a 400, not a silent `standard` | `api/safe_agent_platform.py` |
| `trading.thesis_counter`, `trading.explainability` | same route: `analyse_trade(...)` → `TradeAnalysis`, read-only and `actionable: false` | `api/safe_agent_platform.py` |
| `trading.correlation` | same route: optional `PriceMove` + signals → `correlate(...)` | `api/safe_agent_platform.py` |
| `bus.streaming_partials`, `bus.lifecycle_events` | `orchestrator.track()` publishes through `TaskLifecycle`, so an illegal transition is refused and a task is not published twice | `ai/agent/orchestrator.py` |
| `a11y.contract_enforced` | `hub/a11yRuntime.ts`: the §27 contract audited against the live DOM, mounted once in `PresenceCore`; 9 cases in `hub_a11y_runtime.test.ts` | `hub/PresenceCore.tsx` |
| `input.pointer_gestures`, `input.pointing_resolves` | `PresenceStage` consumes `recogniseGesture` / `pointingAt` from `hub/gestures.ts`; the module had been imported by nothing outside its tests | `hub/PresenceStage.tsx` |

### What the numbers mean now

`readiness_report()` is the measurement, and it is re-measured on every run:

* `unknown` is still reachable — a live row with no registered consumer reports
  `unknown`, asserted on a synthetic row in
  `tests/unit/test_capability_consumers.py`, so finishing the backlog cannot
  fail the test that guards the honest default.
* `not_applicable` is reserved for the four §4 layer roll-ups, which
  `layer_state()` derives from the rows beneath them and which have no consumer
  by design.
* Every one of the 228 registered consumers is re-resolved by AST import — file,
  module, and symbol — before the row passes.
