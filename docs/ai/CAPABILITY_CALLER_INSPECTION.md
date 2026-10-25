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
| presence.xr_abstraction | `selectRenderer` | **still dead** | see "Open" below |
| workspace.surface_types | `RENDERED_KINDS` | **reached, wired** | `SurfaceView` decides drawability from it, and falls back to `representationFor` (§21) |
| workspace.priority_tiers | `SPAN_BY_PRIORITY` | reached (static) | used by `rawSpan` in `hub/layout.ts` |
| workspace.layouts | `LAYOUTS` | **reached, wired** | `PresencePanel` validates a saved named layout against it before restoring |

Totals now: 15 reached, 1 dead outright (`selectRenderer`). Of the nine unreached
modules, eight are wired (below) and one is an open owner decision (`hub/flag.ts`).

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

1. **`hub/flag.ts` — what `VITE_HUB_ENABLED` controls.** Its own comment says the flag
   decides whether AI Core opens on the Presence tab. The page does not read it: a
   superadmin lands on Presence regardless, and `pages/AICore.tsx` records that as a
   decision (test `ai_core_opens_on_presence.test.tsx`). Production sets the flag to
   `true`, so either reading gives the same production behaviour today.
   **Recommendation:** keep the landing unconditional, as the test records, and change
   `flag.ts`'s comment and its test to say so; or make the landing read the flag and
   update that test. I did not change the landing, because the test records it as a
   decision and reversing a recorded decision is an owner call.
2. **`selectRenderer` and `RENDERERS` (`hub/projection.ts`).** The table says
   **no WebGL backend exists**, but `hub/PresenceStage.tsx` mounts `AIHubThreeScene`,
   a Three.js scene, which runs on WebGL. The table is stale. **Recommendation:**
   make `webgl` availability a runtime feature check, then have `PresenceStage` ask
   `selectRenderer('webgl')` before mounting the 3D scene. Alternatively, delete
   `selectRenderer` and the table. Either change alters what the presence claims about
   its own renderer, so I did not make it unasked.

### Open: next steps

- Render tests exist for every wired module above. The static chain itself is still not a render proof.
- Owner decisions 1 and 2 above, for `hub/flag.ts` and `selectRenderer`.
