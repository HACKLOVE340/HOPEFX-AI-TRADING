> **Handover snapshot, written during the 2026-11 consolidation.** Figures and claims are as of that
> date and may be stale; the scripts and registers (`python scripts/backlog_report.py`,
> `docs/audit/CORRECTION_REGISTER.md`, `docs/REGISTRY.toml`) are the source of truth, not this file.
> The same owner decisions are recorded in `docs/ai/OWNER_DIRECTIVES.md` (directives 24-27 were added
> 2026-11-26). Content below is unchanged from the original.

# HOPEFX branch / PR-head inventory (read-only)

Measured 2026-11-11 in /home/user/hopefx-wt. Base = `origin/main` = `e71fa09e3` (2026-11-08 22:35, merge of PR #412).
Ahead/behind = `git rev-list --left-right --count origin/main...REF` printed as `behind ahead`.
"unique(+)" = `git cherry origin/main REF` commits whose patch is not in main. Squash merges defeat patch-id, so "+" can still be landed content; where I checked file presence I say so.
Nothing was checked out, merged, reset or edited. Raw data: `refs.txt`, `tree_*.txt`, `brave_only.txt`, `arena_only.txt` in the same directory.

## 0. Headline

1. **The valuable unmerged work is one linear chain on `origin/claude/brave-hamilton-f9ih9s` (tip `71b14920a`, 54 commits, 2026-11-08 to 11-11).** It holds ~299 files main lacks: `ai/frameworks/` (19), `ai/agent/credentials.py`, `ai/agent/a2a.py`, `ml/trainers/`, `ml/research/`, `ml/compression/`, `ml/label_efficiency/`, `ai/perception/providers.py`, `ai/learning/decision_capture.py`, `scripts/local_ci.py`, `docs/LOCAL_CI.md`, the 60-domain and 320-capability TOML registers, the presence signals/layout work and 4 presence evidence PNGs. It is a superset of `claude/local-ci` and `claude/hopefx-60-domain-register` (both ancestors of it) and `wt/cancel-confirm` is the same tip.
2. **Those 3 claude branches share NO ancestry with main** (merge-base empty; root commit `dc686c663`, 2026-11-08 08:27; grafted/shallow). `git merge`/range cherry-pick will not behave; the tree is main + 299 added files + 75 modified files, 0 files deleted.
3. **Do not overlay the whole tree.** Of the 75 files brave modifies, at least 30 were also changed on main since 2026-11-07 (e.g. `app.py`, `api/ml_ops.py`, `core/idempotency.py`, `core/startup_factories.py`, `scripts/correction_register.py`, `docs/REGISTRY.toml`, `tests/conftest.py`, `frontend/src/components/ai/PresencePanel.tsx`). Overlaying would revert main's work. Take the 299 ADDED files, then hand-merge the M files.
4. **`origin/arena/340fc2bc-hopefx-ai-trading` (tip `cccfa53c1`, 221 ahead / 1072 behind, 2026-10-13 to 10-19)** is the only holder of: `docs/ai/research/2026-10-17/` (15 deep + 75 item notes + voice-playback-ownership.md), `execution-kits/` (24 files), `frontend/src/hub/spatial/` (24 files, canvas "SpatialScene" + per-page scenes), `frontend/src/pages/intelligence/` (23 files incl. `HologramWorkspace.tsx`), `docs/ai/prototypes/stage-b-gold-head/index.html`, the per-reference review docs. 407 files main lacks. It also LACKS 1081 files main has (older base). 213 of its 214 commits are not patch-equal to main.
5. **Presence/3D world:** the Three.js AI Hub scene (`9d2edcbf4`, 2026-10-20) IS an ancestor of main, but main later deleted `frontend/src/pages/AIHubScene.tsx/.css`, the concept art `frontend/public/AI-Hub-App-Concept.webp` and `frontend/src/test/ai_hub_scene_interactions.test.tsx` (deleted in `c5aa07c3d` and `e449d951d`). They are recoverable from history. `frontend/src/hub/AIHubThreeScene.tsx` is still on main and imported by `PresenceStage.tsx` and `projection.ts`. No .glb/.gltf/.fbx/.vrm/.obj file exists in the trees of main, brave, arena, codex-scale (listed, 0 matches).
6. **No new skills and no connector/MCP config** exist on any unmerged ref: `git diff origin/main brave -- .claude .github .mcp.json` is empty; no ref tree has `.mcp.json`; the only skill delta is that main HAS the 16 `modelopt-*` skills + `_vendor` (102 files) which arena lacks. Only MCP-related code is on main: `ai/tools/mcp_readonly.py`.
7. Everything else (62 PR heads, tag, codex-scale, chore/regenerate-lockfile, PRs 399/402/403/405/392/395/311/318) is merged, squash-merged or a stale 1-commit dependency bump.

## 1. Summary table (refs with unique commits)

| Ref | tip | behind / ahead | Latest subjects / what it is | Unique value | Cherry-pick? |
|---|---|---|---|---|---|
| `origin/claude/brave-hamilton-f9ih9s` = `wt/cancel-confirm` = (local `refs/heads/claude/brave-hamilton-f9ih9s` is older, at `6446a6eea`) | `71b14920a` | 7990 / 54 (unrelated history) | "reuse core.side.normalise_side", "keep Idempotency-Key reserved after ambiguous broker outcome (HFX-EX...)", "adopt broker positions with canonical BUY/SELL", "report an order cancelled only when the broker confirmed it (HFX-OMS-016)" | Superset of the two below + 4 trading-safety fixes (cancel confirmation, idempotency, positions) with 3 new tests and `brokers/cancel_outcome.py` | **YES.** Best single source. Take the 299 added files; hand-merge the 75 M files (30+ conflict with main). The 4 trading fixes (last 4 commits, 11-11) are the highest-value money-path items |
| `origin/claude/hopefx-60-domain-register` = local same name = `pr/414` | `6446a6eea` | 7990 / 50 | "document AB_END_DATE; regenerate API_ENDPOINTS.md" (PR #414 head) | Ancestor of brave tip; adds 60-domain register, 320 crosswalk, frameworks, perception, learning loop, local CI, presence layout | **YES, via brave** (it is brave minus the last 4 commits). If the owner wants PR #414 alone, this is it |
| `origin/claude/local-ci` | `127a93295` | 7990 / 45 | "local CI setup installs with --no-cache-dir" | Ancestor of both above. `scripts/local_ci.py`, `docs/LOCAL_CI.md`, hash-chained evidence `docs/audit/evidence/local-ci/INDEX.jsonl`, plus everything from 11-08 to 11-09 10:22 | **MAYBE.** Only if wanting local CI without the 11-09 presence/analyzer/lint fixes. Otherwise superseded |
| `origin/arena/340fc2bc-hopefx-ai-trading` | `cccfa53c1` | 1072 / 221 | "implement truthful standalone page operations", "close P0 route guard and mobile ownership gaps", "Master Control the sole superadmin shell" | 407 files main lacks: reference research corpus, execution-kits, spatial canvas scenes, intelligence workspaces, 4 reference reviews, stage-b-gold-head prototype, `ai/hub/kit_verifier.py`, 45 `audit-2026-10/browser` files. Many of its commits predate and overlap squashed main content (UNVERIFIED which of the 213 "+" commits are truly absent) | **MAYBE (docs/research: YES; code: NO).** Take `docs/ai/research/2026-10-17/**`, `docs/ai/*REFERENCE_REVIEW*`, `docs/ai/REFERENCE_INTEGRATION_POLICY.md`, `docs/ai/prototypes/stage-b-gold-head/`. Treat `execution-kits/` and `hub/spatial/` as design reference; main's `hub/spatial.ts`, route/page structure has diverged 1000+ commits |
| `origin/claude/arena-60-domain-register` | `30b06aa87` | 3 / 1 | "Arena 60-domain capability register with resolving checker" | `docs/ai/specs/ARENA_60_DOMAINS.toml`, `scripts/arena_capabilities.py`, `tests/unit/test_arena_capabilities.py` (+1 line CLAUDE.md). A separate register from brave's `AI_60_DOMAINS.toml`; brave does not contain these 3 files | **MAYBE.** Overlaps in purpose with `AI_60_DOMAINS.toml`; pick one register |
| `pr/390` | `ce40a23a5` | 1142 / 1 | "require human authorization for model promotion" | Touches `ml/continuous_learning.py`, `api/ml_ops.py`, 2 tests. cherry "+" (not in main). Stale base | **YES (small, safety).** Rebase by hand; aligns with the project's no-auto-promotion rule |
| `pr/395` | `42e3a754f` | 240 / 17 | "align bundle and workflow regression fixtures"; "package review-only model bundles" | Files `scripts/ci/package_model_bundle.py`, `scripts/retrain_model_bundle.py` are present on main (squashed as #407/#405) | NO (landed; verify test fixtures only if concerned) |
| `pr/392` | `14eacab5c` | 1077 / 71 | arena/ba94b376 merge head | All 272 files it ADDS are already on main (checked); 358 M files UNVERIFIED | NO |
| `pr/399`,`402`,`403`,`405` | `1a065a184`,`79a40b45c`,`86ae0deaa`,`0cac25308` | ~1083 / 1-2 | Squash commits "(#398)","(#401)","(#400)/(#397)","(#404)" | Main log has `a90e448e0 Ai gateway (#398) (#399)`, `85a4ddc23 ... (#401) (#402)`, `1ca251ad5 ... (#404) (#405)`; (#400)/(#397) merge UNVERIFIED by subject but their diffs vs main are D=238/M=771 stale-base noise | NO |
| `pr/311` | `8f7ed8168` | 2626 / 37 | "Cover the signal scorer..." | cherry: 0 unique, 37 already in main | NO |
| `pr/318` | `bd0491953` | 1918 / 6 | CodeQL path-expression autofixes (`ml/online_learner.py`) | cherry: 0 unique, 5 in main | NO |
| `origin/codex/scale-concurrency-20261013` | `ba0d6e319` | 159 / 1 | "Codex scale (#407) (#408) (#410)" | cherry: patch present in main | NO |
| `origin/chore/regenerate-lockfile` = `pr/396` = `pr/411` | `2804f79a2` | 99 / 2 | "Chore/regenerate lockfile (#413)" | `requirements.lock` (equivalent in main via `18aa34663`) + a 195-byte change to `assets/cover.png` | NO (maybe the cover.png bytes; trivial) |
| `pr/393` | `44aabf9ff` | 99 / 1 | regenerate requirements.lock | Already in main (`18aa34663`) | NO |
| `pr/305,307,310,344,345,346,353` (4 share tip `53dc01641`) | various | 1711-2626 / 1-4 | "chore: regenerate requirements.lock" / quickfix / joblib bumps | Stale lock regenerations | NO |
| Dependabot-style heads `pr/300 301 302 304 308 309 313 330-338 347 352 358-368` etc. | -- | 1710-2626 / 1 | one dependency bump each (frontend, dashboard, mobile-app, pyjwt, Vercel Web Analytics #313) | Stale (months). Re-create through dependabot, do not cherry-pick; vitest 5.0.1 (#334) is the one that broke `npm ci` per CLAUDE.md | NO |
| `origin/gh-pages` | `2a9955592` | 7990 / 50 (unrelated) | "Deployed 4d3f878 with MkDocs" | Built docs site only | NO |
| tag `pre-consolidation-2026-10-30` | `76d0a1d0d` | 855 / 0 | ancestor of main | -- | NO |

Fully merged (ahead = 0), count 62 PR heads + main: `pr/303 306 314 315 316 320 322 325 326 328 335 339 340 341 342 348 349 350 351 354 355 356 357 358 359 360 361 362 363 369-389 (except 387,391 not fetched) 394 397 398 400 401 404 406 407 408 409 410 412 413`. `pr/409` points at the same commit as main's tip.
Note: the shell filter for the `(ahead=1,bump)` list above came from `refs.txt`; the exact membership of "dependabot-style" is by subject text only.

## 2. What brave-hamilton adds over main (verified: `comm -13 tree_main tree_brave` = 299 files)

By top-level dir: ai 157, tests 66, ml 44, docs 12, frontend 8, scripts 6, requirements-frameworks.txt, requirements-perception.txt, core 1, brokers 1, api 1, alembic 1.
Frontend files added: `frontend/src/hub/presence/LayoutSwitch.tsx`, `frontend/src/hub/presenceSignals.ts`, `frontend/src/lib/aiIntelligenceLive.ts`, `frontend/src/lib/presenceLayout.ts`, tests `ai_pages_show_no_fake_live_figures`, `presence_layout_switch`, `presence_picture_hotspots_go_somewhere`, `presence_signals_reach_the_face`.
Docs added: `docs/LOCAL_CI.md`, `docs/ai/AI_PRESENCE_ACTUAL.md`, `docs/ai/AI_UNIFICATION_AUDIT.md`, `docs/ai/REFERENCE_UTILIZATION.md`, `docs/ai/specs/AI_60_DOMAINS.toml`, `docs/ai/specs/AI_320_CAPABILITY_CROSSWALK.toml`, `docs/audit/evidence/local-ci/INDEX.jsonl`, `docs/audit/evidence/perception-providers-2026-11-09.json`, 3 presence-evidence PNGs + `drive.cjs`.
Scripts added: `ai_capability_crosswalk.py`, `ai_domain_capabilities.py`, `fetch_perception_weights.py`, `learning_cycle.py`, `local_ci.py`, `setup_ai_env.sh`.
Last 4 commits only on brave (not on 60-domain/#414): 75e75c4bd cancel confirmation (HFX-OMS-016), 5b3a98b6d canonical BUY/SELL on adopted broker positions, c2a3c711e Idempotency-Key reservation after ambiguous outcome, 71b14920a reuse `core.side.normalise_side`.
Caveat: main's own CLAUDE.md and the repo instructions loaded in this session already describe these as present; they are NOT in main's tree (`git ls-tree origin/main -- ai/frameworks scripts/local_ci.py ai/agent/credentials.py ml/trainers ai/learning/decision_capture.py` returns nothing).

## 3. REFERENCES INDEX

Status column: ON MAIN = path listed in `git ls-tree -r origin/main`. "Named only" = a repo/URL recorded inside a register doc, not vendored in any tree.

### 3a. Reference registers and research documents
| Path | Held by | On main? |
|---|---|---|
| `docs/ai/research/DESIGN_REFERENCES_2026-10-23.md` | main, brave, codex | yes |
| `docs/ai/research/REFERENCE_REPOSITORIES_2026-10-18.md` | main, brave, codex | yes |
| `docs/ai/research/REFERENCE_REGISTER_91.md` (R-01..R-91; itself says the 91 local records are absent) | main, brave | yes |
| `docs/ai/research/PINNED_REFERENCE_GAP_MAP_2026-10-23.md` | main, brave | yes |
| `docs/ai/research/AI_CORE_BOPS_PARITY_2026-10-23.md`, `CAPABILITY_REACHABILITY_2026-10-23.md`, `MODELOPT_MACROCYCLES_SPEC_2026-10-18.md`, `QUANT_VALIDATION_RESEARCH_2026-10-09.md`, `SCREENSHOT_REVIEW_2026-10-23.md` | main | yes (9 files total under docs/ai/research on main) |
| `docs/ai/OWNER_DIRECTIVES.md`, `docs/ai/PRESENCE_COMMAND_CENTER.md`, `docs/ai/AI_HUB_*.md` (DECISIONS, PLATFORM_PLAN, REMAINING_PLAN, SPATIAL_REDESIGN_HANDOVER), `docs/ai/AI_CORE_PRESENCE_PHASE1_REPORT_2026-10-25.md`, `docs/ai/specs/SPATIAL_INTELLIGENCE.md` | main | yes |
| `docs/ai/REFERENCE_UTILIZATION.md` | brave (and chain) | NO |
| `docs/ai/research/2026-10-17/deep/01-42.md` ... (15 files) | arena only | NO |
| `docs/ai/research/2026-10-17/items/*.md` (75 files, e.g. `01-apex-ui.md`, `02-rea.md`, `05-manimgx.md`, `06-bops.md`, `20-rhubarb.md`, `37-mozilla-hubs.md`, `46-mcp-spec.md`) | arena only | NO |
| `docs/ai/research/2026-10-17/voice-playback-ownership.md` | arena only | NO |
| `docs/ai/research/HOPEFX_AI_HUB_REFERENCE_CATALOGUE_2026-10-17.md` | arena only | NO |
| `docs/ai/REFERENCE_INTEGRATION_POLICY.md` ("one maintained policy for six external references") | arena only | NO |
| `docs/ai/APEX_UI_REFERENCE_REVIEW_2026-10-16.md`, `MANIMGX_REFERENCE_REVIEW_2026-10-16.md`, `NAUTILUS_TRADER_REFERENCE_REVIEW_2026-10-16.md`, `OPENTERMINAL_REFERENCE_REVIEW_2026-10-16.md`, `BOPS_CAPABILITY_MAP_2026-10-16.md`, `MANIMGX_AGENT_HANDOFF.md`, `AI_HUB_CAPABILITY_INVENTORY_2026-10-17.md` | arena only | NO |
| `docs/audit/APEX_UI_AI_HUB_COMPOSITION_DIRECTIVE_2026-10-16.md`, `DASHBOARD_50_PRODUCT_RESEARCH_2026-10-16.md`, `ARENA_STANDING_IMPLEMENTATION_DIRECTIVE_2026-10-16.md`, `ELITE_WORKSPACE_STANDARDS.md` | arena only | NO |

The REFERENCE_REGISTER_91 file lists 91 upstream repos (e.g. OpenHands, LangGraph, React Flow, AgentOps, OpenTerminal, APEX-UI, D-ID, OpenAI Realtime, LiveKit Agents, ECharts, Three.js, WCAG 2.2, WAI-ARIA, Synthesia, HeyGen, Tavus, NVIDIA ACE, MetaHuman, Inworld, Convai, OpenVoice, Wav2Lip, MuseTalk, SadTalker ...). I read rows R-01..R-34 only; R-35..R-91 UNVERIFIED by me.

### 3b. Reference repositories named (pins read from the main docs; not vendored)
APEX-UI `RubenM1990/APEX-UI` pin `a8732fad1078a809cadfa810cb0d89cf4445dbed` (MIT; the 3D-core/orb/graph pattern, read at the pin 2026-10-23) · BOPS `OrgoAI/bops` (FSL-1.1-ALv2; pin `62c7f98d` in gap map, `...` earlier in repo register) · REA `morluto/rea` `093ce695` · OpenTerminal `ErTasselli/OpenTerminal` `aed097c6` · OpenBB `cbf37e1f` · ManimGX `academa-labs/manimgx` `cfd33af5` · NautilusTrader `6875261266` (LGPL) · LEAN `d4cac375` · Freqtrade `23eeadc8` (GPL) · Hummingbot `9af100d6` · vn.py `c6e231ca` · NVIDIA Model-Optimizer `d7cbff34` (the only one vendored). Also named: Strata, Open Exchange Trading UI, Wick, CCXT, Jesse (audit section 7.8; not in register). All of this is on main in docs.

### 3c. Vendored / installed
`.claude/skills/_vendor/modelopt-d7cbff34/**` (101 files) + `.claude/skills/modelopt-*` adapters (16) + `.claude/skills/licenses/ModelOpt.Apache-2.0.txt`: ON MAIN and brave; ABSENT on arena (older). No other vendored reference repo found on any ref.

### 3d. Images / art
| Path | Size / blob | Held by | On main? |
|---|---|---|---|
| `frontend/public/hub/ai-core-presence.webp` (approved reference picture, 135,222 B) | main | main, brave, codex | yes |
| `docs/ai/ai-core-presence-startup-preview.png/.html`, `docs/ai/assets/ai-presence-command-center.png` | main | yes |
| `docs/ai/presence-evidence/2026-11-09-ai-core-presence.png`, `...-command-center-layout.png`, `...-model-route-hotspot.png`, `drive.cjs` | brave chain | NO |
| `frontend/public/AI-Hub-App-Concept.webp` (718,828 B, blob `1b7f37bb3`) | history: present at `e449d951d^` and in `9d2edcbf4` | DELETED from main in `e449d951d`; recoverable |
| `audit-2026-10/design/*.png` (wp07/wp10/wp12 prototype frames, media-depth-browser.png) | main, brave, arena | yes |
| `.glb .gltf .fbx .vrm .obj .hdr .ktx2` | none found in main, brave, arena, codex trees | -- |
| `docs/ai/prototypes/stage-b-gold-head/index.html` (gold head prototype) | arena only | NO |

### 3e. Skills and connectors
No skill outside main's 71+16 exists on any unmerged ref (diff empty). `.mcp.json`: absent on every ref examined (main, 10 unmerged heads). Related code on main: `ai/tools/mcp_readonly.py`, `ai/capabilities/**`, `docs/architecture/capability-adapters.md`. Arena adds `execution-kits/` (runner + 6 kit contracts + backtest/report releases), `ai/hub/kit_verifier.py`.

## 4. Presence/3D world material (exact paths + shas)

On main (listed, present):
- `frontend/src/hub/AIHubThreeScene.tsx` (15,248 B; last touched `e449d951d`, introduced `9d2edcbf4`); imported by `frontend/src/hub/PresenceStage.tsx` and `frontend/src/hub/projection.ts`.
- `frontend/src/hub/PresencePicture.tsx` + `PresencePicture.css` (last `18aa34663`; feature `3a63d9f9c` "ground presence in live evidence", picture commit `b4b87195a`).
- `frontend/src/hub/head.ts`, `headModes.ts`, `sceneFrom.ts`, `sceneGraph.ts`, `spatial.ts`, `panelSchema.ts`, `presence/panelField.ts`, `presence/CommandCenter.tsx`, `presence.ts`, `presenceLife.ts`, `presencePose.ts`, `presenceSources.ts`, `presenceSummons.ts`, `presenceDock.ts`, `presenceDemo.ts`, `AiTaskPanel.tsx`; 96 files under `frontend/src/hub/` in total.
- Tests on main: `hub_live_presence_3d.test.tsx`, `hub_live_presence_figure_identity.test.ts`, `presence_picture.test.tsx`, `presence_reference_zoom.test.tsx`, `presence_command_center.test.tsx` etc.
- Backend: `ai/spatial/{world,playback,simulation,compare,timeline,assurance}.py`, `ai/hub/*`, `api/geospatial.py`, `devices/geospatial.py`.
- Words "citadel" and "humanoid" appear only in docs on main (`docs/ai/AI_HUB_DECISIONS.md`, `AI_HUB_REMAINING_PLAN.md`, `AI_HUB_SPATIAL_REDESIGN_HANDOVER.md`, `PLATFORM_OPERATIONALIZATION_PLAN_2026-10-20.md`, `PRESENCE_COMMAND_CENTER.md`). No code file or asset on any ref is named for citadel, house/room, avatar, or curved panel (searched filenames in main, brave, arena, codex trees and content of frontend/src, docs/ai, ai/hub, ai/spatial in main, arena, brave: 0 hits for "curved panel"/"CurvedPanel").

Recoverable from history (not on main):
- `9d2edcbf4` (2026-10-20 01:55, "feat(ai-hub): add spatial institutional hub"; ancestor of main) added: `frontend/src/pages/AIHubScene.tsx` (blob `28a61b469` at `c5aa07c3d^`), `frontend/src/pages/AIHubScene.css` (`18f051af6`), `frontend/src/test/ai_hub_scene_interactions.test.tsx` (`7bf70e828`), `frontend/public/AI-Hub-App-Concept.webp`, `docs/ai/AI_HUB_SPATIAL_REDESIGN_HANDOVER.md`, etc.
- Removed by `e449d951d` (webp) and `c5aa07c3d` (2026-10-23, "AI Core: retire the AI Hub scene"; page, css, test). Restore: `git show c5aa07c3d^:frontend/src/pages/AIHubScene.tsx`.
- 9d2edcbf4 is contained in main, `chore/regenerate-lockfile`, `claude/arena-60-domain-register`, `codex/scale-concurrency-20261013`, pr/385, 393-397 and others.

Not on main:
- arena `cccfa53c1`: `frontend/src/hub/spatial/{SpatialScene.tsx, DrilldownInspector.tsx, drill.ts, provenance.ts, liveBoard.ts, sessionBoard.ts, lastBodies.ts, alertsScene.ts, analyticsScene.ts, autoScene.ts, consoleScene.ts, controlRoomScene.ts, correlationScene.ts, deskScene.ts, nuclearScene.ts, operationsScene.ts, ordersScene.ts, pnlScene.ts, positionsScene.ts, registryScene.ts, replayScene.ts, settingsScene.ts, walletScene.ts, watchScene.ts}` (24 files; orthographic canvas projection via `hub/surface3d.ts`, no Three.js), `frontend/src/hub/PresenceAsk.tsx`, `micBus.ts`, `frontend/src/pages/intelligence/workspaces/HologramWorkspace.tsx` (+22 other workspace files), `docs/ai/prototypes/stage-b-gold-head/index.html`, `docs/ai/ACTIVE_PRESENCE_VOICE_HANDOFF.md`.
- brave `71b14920a`: `frontend/src/hub/presence/LayoutSwitch.tsx`, `frontend/src/hub/presenceSignals.ts`, `frontend/src/lib/presenceLayout.ts`, presence tests, `docs/ai/AI_PRESENCE_ACTUAL.md`, `ai/` presence signals endpoint (`api/ai_presence_signals.py` is listed in CLAUDE.md; I did not separately list it, UNVERIFIED path).

## 5. UNVERIFIED / limits
- Whether any of arena's 213 "+" commits are already on main in squashed form (file-level only: 407 files absent, but modified files not compared).
- `pr/392` modified-file content (358 files) vs main.
- PR 387/391 and unknown numbers are not fetched refs.
- Rows R-35..R-91 of REFERENCE_REGISTER_91 and the contents of the 75 item notes were not read.
- Merge status of GitHub PR objects themselves (only ref ancestry was examined; no GitHub API calls).
