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

## Open: module reached, symbol referenced only inside its own file

For these 17 rows the module is imported by a production component, but the named
symbol does not appear outside its own definition file (tests excluded). Whether the
symbol is reached depends on an exported function being called from a rendered
page, which this pass did not trace. They are not verified reached, and not verified dead.

| Row | Symbol | Module | Production importer(s) seen |
|---|---|---|---|
| load.background_collapse | `COLLAPSE_ABOVE` | `frontend/src/hub/layout.ts` | `components/ai/WidgetWorkspace.tsx`, `components/ai/PresencePanel.tsx` |
| voice.pronunciation | `PRONUNCIATIONS` | `hub/pronunciation.ts` | `hooks/useVoice.ts` |
| voice.preferences | `clampPreferences` | `hub/voicePrefs.ts` | `components/Toast.tsx`, `pages/NotificationsPage.tsx` |
| ui.accessibility | `PanelA11y` | `hub/panelSchema.ts` | `hub/PresenceStage.tsx`, `hub/SurfaceView.tsx` |
| a11y.screen_reader | `LiveRegionRegistry` | `hub/a11yLiveRegion.ts` | `hub/PresenceAnywhere.tsx`, `hub/PresenceCore.tsx` |
| a11y.responsive | `breakpointFor` | `hub/a11yBreakpoints.ts` | `hub/layout.ts`, `hub/layoutStrategy.ts`, `hub/presenceDock.ts` |
| a11y.contrast_measured | `contrastRatio` | `hub/a11yContrast.ts` | `hub/SurfaceView.tsx`, `hub/VirtualList.tsx`, `hub/useContrastMode.ts` |
| modes.market_analyst, research_scientist, executive_briefing, mission_control, minimal_focus, child_simple | mode ids | `hub/modes.ts` | `components/ai/PresencePanel.tsx` imports `resolveMode`, `readMode` |
| presence.xr_abstraction | `selectRenderer` | `hub/projection.ts` | `components/ai/PresencePanel.tsx`, `hub/PresenceCore.tsx`, `hub/PresenceStage.tsx` |
| workspace.surface_types | `RENDERED_KINDS` | `hub/SurfaceView.tsx` | `hub/PresenceStage.tsx` |
| workspace.priority_tiers | `SPAN_BY_PRIORITY` | `hub/layout.ts` | as above |
| workspace.layouts | `LAYOUTS` | `hub/layout.ts` | as above |

Next step for this group: trace from a mounted route to each symbol with a
call-graph walk over `frontend/src`, or add a render test per row. Until then
the honest status is "open", not "live".
