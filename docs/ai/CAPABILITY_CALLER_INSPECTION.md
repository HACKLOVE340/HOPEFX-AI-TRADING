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
