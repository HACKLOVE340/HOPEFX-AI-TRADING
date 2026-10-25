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

## NOT reached (a real finding)

| Row | Symbol | Finding |
|---|---|---|
| improve.honest_cycle_report | `CycleReport` | `ai/improve/cycle.py:run_cycle` has **no production caller**. Its only references are its own definition and an import inside `ai/improve/patcher.py`. |
| improve.patch_generator | `GatewayPatcher` | Imported only by `ai/improve/cycle.py` and its own module. Unreached because `run_cycle` is unreached. |

**Decision needed (owner):** wire the self-improvement cycle to an operator-triggered
route, or delete `ai/improve/cycle.py` and `ai/improve/patcher.py` and their capability rows.
Recommendation: delete, unless an owner wants the loop. A capability that answers
"live" with nothing calling it is the dead-control shape `AGENTS.md` warns about.
Left open here because it removes or grows a feature.

## Frontend trace (17 rows, traced 2026-10-25)

Tool: `scripts/frontend_reachability.py --from-capabilities`. It builds the import
graph of `frontend/src` from `main.tsx` (369 sources; 359 reachable, 10 not). For
each row it checks whether the symbol is used by a declaration that is itself
reachable. Comments are stripped before counting, and a declaration's own name does
not count as a use.

Limits, stated plainly: the graph follows static imports only (no dynamic `import()`
expansion is needed here, but `React.lazy` targets are followed as imports). The
"used in reached code" check is a regex and name-closure approximation over
top-level declarations. It shows static reachability, **not** that a user can see
the code render. Each reached row still needs a render test before it is called live.

| Row | Symbol | Verdict | Basis |
|---|---|---|---|
| load.background_collapse | `COLLAPSE_ABOVE` | reached (static) | used by `place` in `hub/layout.ts`, which reached code imports |
| voice.pronunciation | `PRONUNCIATIONS` | reached (static) | used by `pronounce` in `hub/pronunciation.ts` |
| voice.preferences | `clampPreferences` | **not in production** | `hub/voicePrefs.ts` is unreached. Its only caller is `test/hub_voice_conversation.test.ts`. The production importers in the earlier note (`Toast.tsx`, `NotificationsPage.tsx`) import `lib/voicePrefs.ts`, a different module. |
| ui.accessibility | `PanelA11y` | reached (static) | used by `PanelDescriptor` and `describePanel` in `hub/panelSchema.ts` |
| a11y.screen_reader | `LiveRegionRegistry` | reached (static) | used by `liveRegions` in `hub/a11yLiveRegion.ts` |
| a11y.responsive | `breakpointFor` | **dead in production** | used only by `isNarrow`, which no reached file uses |
| a11y.contrast_measured | `contrastRatio` | **dead in production** | used only by `describeContrast` and `meetsContrast`, which no reached file uses |
| modes.market_analyst, research_scientist, executive_briefing, mission_control, minimal_focus, child_simple | mode ids | reached (static) | in `MODES`, `ModeId`, `readMode` in `hub/modes.ts`, which `PresencePanel.tsx` imports |
| presence.xr_abstraction | `selectRenderer` | **dead** | appears only at its definition in `hub/projection.ts` |
| workspace.surface_types | `RENDERED_KINDS` | **dead** | appears only at its definition in `hub/SurfaceView.tsx` |
| workspace.priority_tiers | `SPAN_BY_PRIORITY` | reached (static) | used by `rawSpan` in `hub/layout.ts` |
| workspace.layouts | `LAYOUTS` | **dead** | appears only at its definition in `hub/layout.ts` |

Totals: 11 reached (static), 1 test-only, 2 dead in production (used only by unreached
code), 3 dead outright. Those 3 are the same shape as the `ai/improve` finding above.

### Unreached frontend modules (production bundle)

Nine modules under `frontend/src` are not reachable from `main.tsx`. A tenth file
(`vite-env.d.ts`) is a type declaration and is excluded.

`hooks/useFetch.ts`, `hooks/useOptimistic.ts`, `hub/a11yMotion.ts`,
`hub/actionPolicy.ts`, `hub/flag.ts`, `hub/listening.ts`, `hub/representation.ts`,
`hub/voicePrefs.ts`, `hub/workspaceStore.ts`.

**Decision needed (owner):** for each module, either wire it to a mounted route or
delete it along with its tests. Recommendation: delete the modules that have no
caller outside their own tests, and remove the `selectRenderer`, `RENDERED_KINDS`,
`LAYOUTS`, `breakpointFor` and `contrastRatio` exports with them. Deleting a module
that is part of a feature the owner wants is a product call, so this is not done
here. Until decided, these modules are unreached production code, not live features.

### Open: next steps

- Add a render test per reached row (the chain above is static only).
- Owner decides wire-or-delete for the 9 unreached modules and the 5 dead symbols.
