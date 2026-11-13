# Branch salvage review, 2026-11-12

Read-only except for the one cherry-pick named below. Each patch was tried with `git cherry-pick -n` against the tip of `claude/brave-hamilton-f9ih9s` in a throwaway worktree and reset. Nothing was applied to the working branch, nothing deleted or tagged.

Method limits: "applies" means it applies cleanly to the branch tip, not that it is wanted; "conflict" patches mostly conflict because they sit on top of earlier patches in the same stack (apply the stack in order, or port by hand); "obsolete" means every conflicting file is gone from the branch tip. Value of each change was not judged beyond its subject line.

## Count table

| Source | ALREADY-IN-MAIN/BRANCH | VALUABLE-AND-APPLIES | VALUABLE-BUT-CONFLICTS | OBSOLETE |
|---|---:|---:|---:|---:|
| arena/340fc2bc-hopefx-ai-trading (214 patches) | 12 | 12 | 178 | 12 |
| 39 non-merged `pr/*` refs (203 patches) | 95 | 5 | 103 | 0 |

## arena/340fc2bc-hopefx-ai-trading: VALUABLE-AND-APPLIES (clean on the tip)

Archive tag suggestion (tags NOT created; ask the owner first): `archive/arena-340fc2bc-hopefx-ai-trading-2026-11-12` (not created; ask before pushing tags).

| Patch | Subject | Files | Command |
|---|---|---|---|
| `aa319270b` | the pulse animation was an ink change; a named keyframe and a workable control | frontend/src/index.css frontend/src/pages/GeopoliticalRiskPage.tsx | `git cherry-pick aa319270b38a960ec67ad6bfe33ca97ff48ffd2f` |
| `a1e4036aa` | Include the attested private runtime in every fresh checkout | .gitignore | `git cherry-pick a1e4036aa9101bf62a85646a1e503ac24795ab70` |
| `d10da0161` | audit: 2026-10-15 handover checkpoint — current state, checks and next action | audit-2026-10/HANDOVER.md | `git cherry-pick d10da01611fd616d858200b03d280256b6480abf` |
| `1b098f076` | audit: REMAINING's decision list states the live questions, not the answered one | audit-2026-10/REMAINING.md audit-2026-10/build_remaining.py | `git cherry-pick 1b098f0769c76997fc4147bfaf3dace43120aaf9` |
| `d9301063f` | The API endpoint document caught up with the routes, including two entries that  | docs/API_ENDPOINTS.md | `git cherry-pick d9301063f6691aafa63e075b354822de4d5f8c83` |
| `74096df18` | docs: record standing Arena AI Hub implementation directive | docs/audit/ARENA_STANDING_IMPLEMENTATION_DIRECTIVE_2026-10-16.md | `git cherry-pick 74096df183b70e9b68d02c538a8f82860ddba66b` |
| `d71cd717b` | docs: surface standing application repair directive at agent entry point | CLAUDE.md | `git cherry-pick d71cd717ba6828eacbed7b9b5009880807d53680` |
| `fe62e1dc5` | Allowlist the kit identity digests in the governed-action test's fixtures | frontend/src/test/governed_action_panel.test.tsx | `git cherry-pick fe62e1dc5f09c3ce94f0c681b7b386033918f90c` |
| `cb9bb70ee` | docs: preserve 50 product dashboard pattern research and synthesis | docs/audit/DASHBOARD_50_PRODUCT_RESEARCH_2026-10-16.md | `git cherry-pick cb9bb70eeee613581c111d29d704a76a1e95823c` |
| `4289b77a2` | Preserve tested Replay repair patch for repository verification | audit-2026-10/patches/issue-387-replay.patch | `git cherry-pick 4289b77a232e39667e000819dfb049a5a5b680e5` |
| `28356fece` | F-201: retrain the horizon-5 candidate, measure it with the real gate, and leave | ml/saved_models/F201_RETRAIN_EVIDENCE_2026-10-16.json scripts/record_f201_retrain.py tests/unit/test_f201_retrain_was_measured_and_not_promoted.py | `git cherry-pick 28356fece0bc5846e5e90d2b9e3b60607b7365e4` |
| `de59fdd32` | Make the bus test name the identity that authorizes, not the grant it used to ha | tests/unit/test_agent_network_agents_delegate_and_never_invent.py | `git cherry-pick de59fdd32c9fb02d86895c030f06a63a214a06c5` |

APPLIED on the working branch (separate commit `c4bd3d563`, 6 tests of its own pass on 3.12): `28356fece` F-201 retrain evidence + script + test. Other patches with a test of their own: `fe62e1dc5` (frontend test fixture, not run here: no node_modules) and `de59fdd32` (python test; its test run printed unrelated warnings, not verified passing), so neither was applied.

## arena/340fc2bc: VALUABLE-BUT-CONFLICTS (178)

Conflict forecast: the arena fork predates main's #315 merge and later arena merges, so these conflict on files that still exist (listed, first four). Expect to apply by hand or as ordered stacks.

| Patch | Subject | Conflicting files |
|---|---|---|
| `d3e894492` | F-75: the operator surface gets its authorized action path — request, dual con | api/superadmin/trading_interventions.py audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md |
| `8c29b5d4e` | F-76: the AI Hub's tool surface stops reporting a denial as a success | audit-2026-10/FINDINGS.md |
| `daf6eb51f` | WP-10 (backend): saved views, and the counts-match-the-scope rule as a test | api/trading.py audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md |
| `a48dd97fc` | docs: WP-10's landed commit reference is daf6eb5, not the placeholder I typed | audit-2026-10/IMPLEMENTATION-BACKLOG.md |
| `719ccc98d` | WP-10 (review surface): traversed, with the counts rule read back from the DOM | audit-2026-10/FINDINGS.md audit-2026-10/bootstrap.sh audit-2026-10/browser/wp10-inject-ui-defects.py audit-2026-10/browser/wp10-traverse.mjs |
| `ca0ae70c3` | WP-07 step 3 (review surface): the evidence inspector, and the hop the chain can | audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/bootstrap.sh audit-2026-10/browser/wp07-inject-ui-defects.py |
| `a690cb409` | F-77: the pre-trade decision now outlives the response it was made in | api/trading.py audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/bootstrap.sh |
| `943e21010` | F-77 verification: the reads now have a reachability control, and the count matc | audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/design/f77-injected-defects.json |
| `7038da9a3` | F-55 residue: the audit's own tools are inside the undefined-name sweep now | tests/unit/test_no_module_uses_an_undefined_name.py |
| `2fce5203e` | F-78: the highest-risk actions are authorized by a proof of the person, not by a | api/superadmin/step_up.py audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/bootstrap.sh |
| `bddec09ed` | F-79: what a screen can reach is measured now, and the measurement found the 2FA | audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/bootstrap.sh audit-2026-10/design/reachability-injected-defects.json |
| `7ea950913` | The audit's own work, served by the platform it audits (F-80) | audit-2026-10/FINDINGS.md audit-2026-10/bootstrap.sh audit-2026-10/browser/audit-progress-render.mjs audit-2026-10/design/review-surface-injected-defects.json |
| `bad54f906` | Readiness follows the auth store, and the 503 names it (F-33, part) | audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/bootstrap.sh audit-2026-10/design/f33-injected-defects.json |
| `9e159a783` | Stop lying at shutdown, meter work instead of bytes (F-81, F-82, F-83) | api/ws_live.py audit-2026-10/DEVICE_GEO_FRAMEWORK_2026-10-13.md audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md |
| `3651156d1` | The revocation store opens the deployment's Redis, or nothing (F-33, storage hal | audit-2026-10/FINDINGS.md audit-2026-10/bootstrap.sh audit-2026-10/inject_f33_defects.py auth/service.py |
| `eb209add5` | F-84 opened: the biometric authorization has no front end | audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md |
| `e53074440` | F-85: one artifact's verdict shape took the whole register page down | audit-2026-10/FINDINGS.md audit-2026-10/design/review-surface-injected-defects.json audit-2026-10/inject_review_surface_defects.py core/review_surfaces.py |
| `2c8b75312` | F-84: the step-up surface, driven end-to-end — and the two defects that drivin | audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/design/f84-browser-end-to-end.json audit-2026-10/design/f84-injected-defects.json |
| `3a876e279` | F-88, F-89: the sandbox recycle found two things the register had assumed away | audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/bootstrap.sh audit-2026-10/enrol_operator_2fa.py |
| `b0f51ac6c` | WP-12: restore the deleted prototype, make its control a real control | audit-2026-10/browser/prototype-inject-defects.py audit-2026-10/browser/wp07-inject-ui-defects.py audit-2026-10/browser/wp10-inject-ui-defects.py audit-2026-10/design/wp12-prototype-traverse-injected.json |
| `b7cbac5e0` | review surfaces: a control is a run that states its accounting, not a name | audit-2026-10/design/review-surface-injected-defects.json audit-2026-10/design/wp12-prototype-traverse-injected.json tests/unit/test_review_surfaces_are_served_in_the_app.py |
| `baafe3ee6` | audit instrument: four unrunnable instruments, and the stale inventory they fed | audit-2026-10/analyze-anatomy.py audit-2026-10/analyze-drilldown.py audit-2026-10/browser/media-injection-control.py audit-2026-10/build-display-plan.py |
| `215b87d83` | audit-2026-10: ruff clean across the instruments, with behaviour held | audit-2026-10/analyze-anatomy.py audit-2026-10/analyze-drilldown.py audit-2026-10/build-display-plan.py audit-2026-10/build-page-spec.py |
| `1742cb082` | geospatial: the map and location surface an operator can reach | ai/policy/roles.py api/geospatial.py audit-2026-10/inject_geospatial_defects.py tests/unit/test_geospatial_surface_api.py |
| `1721602c4` | geospatial: the map screen, its live control, and the harnesses that can sign in | audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/bootstrap.sh audit-2026-10/inject_geospatial_page_defects.py |
| `3bc1297b8` | F-93: an advanced order was reported as submitted while nothing held it | audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/bootstrap.sh execution/advanced_orders.py |
| `75fc1d762` | F-94: 33 call sites named a design token that is declared nowhere | audit-2026-10/FINDINGS.md audit-2026-10/bootstrap.sh audit-2026-10/design/type-token-injected-defects.json audit-2026-10/inject_type_token_defects.py |
| `b50c712e1` | F-95..F-97: the supervised-agent surface an operator can actually reach | api/safe_agent_platform.py audit-2026-10/bootstrap.sh audit-2026-10/inject_ai_operations_page_defects.py audit-2026-10/source/write-route-reachability.json |
| `d700308f1` | F-98: the replay session's own transport, and a ticket that lied twice | audit-2026-10/FINDINGS.md audit-2026-10/inject_replay_defects.py audit-2026-10/source/write-route-reachability.json frontend/src/index.css |
| `8828ba02a` | F-99: the app could not be rendered in a hosted preview | audit-2026-10/FINDINGS.md tests/unit/test_framing_is_named_never_widened.py |
| `cbd01c830` | F-43 + F-38: the neutral ramp follows the theme, and the palette clears AA | audit-2026-10/FINDINGS.md audit-2026-10/design/colour-token-injected-defects.json audit-2026-10/inject_colour_token_defects.py audit-2026-10/inject_ramp_render_defect.py |
| `523c5cef1` | F-100: the AI surface declared a ground it never painted | audit-2026-10/FINDINGS.md audit-2026-10/inject_ai_surface_defects.py frontend/src/index.css |
| `2e4ee32de` | F-101: the AA gate measured ten tokens; the palette renders words in sixteen | audit-2026-10/FINDINGS.md audit-2026-10/contrast-audit.py audit-2026-10/inject_text_token_defects.py frontend/src/index.css |
| `0e338a5fb` | F-102, F-103, MC-20: the AI ramp, the literal dark surfaces, and an instrument t | audit-2026-10/FINDINGS.md audit-2026-10/design/colour-token-injected-defects.json audit-2026-10/inject_colour_token_defects.py docs/FRONTEND_COLOUR_DEBT.json |
| `9b112bb8a` | F-104, F-105, MC-20 re-applied: the terminal chrome family, the invisible chips, | audit-2026-10/FINDINGS.md audit-2026-10/browser/contrast-rendered.mjs audit-2026-10/codemod_same_hue_chips.py audit-2026-10/design/colour-token-injected-defects.json |
| `b9f21236b` | F-106, F-107, F-108: the AI surface inherited a theme it does not use, 337 ink l | audit-2026-10/FINDINGS.md audit-2026-10/codemod_ink_literals.py audit-2026-10/codemod_same_hue_chips.py audit-2026-10/design/colour-token-injected-defects.json |
| `bf1c2ea17` | F-109: 87 inks sitting on a solid fill that is not their ground, --focus measure | audit-2026-10/FINDINGS.md audit-2026-10/browser/contrast-rendered.mjs audit-2026-10/codemod_ink_literals.py audit-2026-10/design/colour-token-injected-defects.json |
| `628b0f5c6` | F-110/F-111/F-112/F-113 — the light theme measures clean on all 12 focus route | .gitignore audit-2026-10/FINDINGS.md audit-2026-10/codemod_ink_literals.py audit-2026-10/design/colour-token-injected-defects.json |
| `e7cc4498e` | F-117…F-121: reveal-pass measurement, the light theme's last ink failures, and | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/browser/contrast-rendered.mjs audit-2026-10/build_remaining.py |
| `5a8865459` | census instrument: scroll the element that actually scrolls; veil campaign tooli | audit-2026-10/browser/contrast-rendered.mjs audit-2026-10/codemod_status_palette.py audit-2026-10/codemod_veil_pins.py audit-2026-10/restore_border_veils.py |
| `dfe47bdf9` | F-122: 14 residual contrast rows fixed at the mechanism (light + dark) | frontend/src/components/FixApprovalQueue.tsx frontend/src/components/intelligence/MlSafetyStrip.tsx frontend/src/components/panels/LiveSignalFeed.tsx frontend/src/components/sidebar/Sidebar.tsx |
| `1d172f1df` | register: F-122 (the 21 measured rows, fixed) and MC-17 (the census that measure | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md |
| `0f32c082c` | register: F-122 re-measured clean; MC-17 result; MC-20 addendum (the control tha | audit-2026-10/FINDINGS.md |
| `d815193ec` | F-123: the dark theme's four root causes (24 measured rows) and the route list's | frontend/src/components/panels/MacroCalendar.tsx frontend/src/pages/AuditLog.tsx frontend/src/pages/BotOperations.tsx frontend/src/pages/PricingPage.tsx |
| `4f48a4e42` | register: F-123 — the dark theme's four root causes behind 24 rows (65 rows /  | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md |
| `06f1c1407` | F-124 + F-125: the wildcard route's session, and 75 colours resolved at import | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/codemod_module_scope_colors.py frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx |
| `be4ebdfc7` | register: F-124 verified by measurement; the light pass on the 13:17 build | audit-2026-10/FINDINGS.md |
| `6f80d7550` | F-126: the veil gate read one palette twice, and capped by the wrong theme | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/codemod_same_role_tint.py frontend/src/components/FixApprovalQueue.tsx |
| `e552f6bcc` | F-103: 87 dark literals swept by role, and the var() fallback that was the value | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/codemod_theme_literals.py docs/FRONTEND_COLOUR_DEBT.json |
| `08d535c5d` | audit instruments: a census summariser, census provenance, and the ground rule t | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/browser/summarise_census.py |
| `61cb9f80e` | evidence: keep the census artifacts, and measure F-33's residual | audit-2026-10/FINDINGS.md audit-2026-10/evidence/README.md audit-2026-10/evidence/dark97e.json audit-2026-10/evidence/dark97g.json |
| `0457cafa5` | F-103 closed: dark grounds and fixed-role rgba swept, 76 chip fills pinned, clas | api/health.py audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/codemod_dark_grounds.py |
| `bc9775a64` | F-126 accepted on build #8; F-127's re-measurement landed; the follow-on ink row | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/evidence/README.md audit-2026-10/evidence/dark97i.json |
| `6f4655d4b` | F-33 closed: 26 remaining REDIS_URL sites → 0, ratchet zero-tolerance | api/community_chat.py api/gateway.py api/notifications.py api/status.py |
| `c1165c554` | F-128/129/130: three live defects found while verifying F-47 — and fixed | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/evidence/build10-chip-dark.json audit-2026-10/evidence/build10-chip-light.json |
| `36fe30dcd` | F-46 reconciled: verified fixed on the running platform, row closed | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md |
| `67f1ca3f3` | F-131…F-136: a page reading fields its API never sent, one flag with two defau | api/graphql_schema.py api/trading.py audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md |
| `1297c4510` | F-137 + MC-19/MC-20: the leaderboard ranks from the durable store, the route inv | api/social_feed.py audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/depth/per-page.tsv |
| `9dfaec125` | The landing page draws, and a refusal is not a zero | api/backtesting.py audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/evidence/backtest-dark.json |
| `b2e01d873` | F-139: the landing page gets a command strip and a blotter that sorts | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/evidence/dashboard-strip-light.json frontend/src/components/dashboard/CommandStrip.tsx |
| `13453e714` | F-140: say which build is on screen, and finish the dashboard's visual pass | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md frontend/src/pages/Dashboard.tsx |
| `587c0d1ad` | F-141/F-142: show real pre-trade limits, restore breach listening, prove dashboa | api/ws_live.py audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/analyze-anatomy.py |
| `b98d95bd5` | F-41/F-143: make the trade blotter operable without broadening close scope | CLAUDE.md audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/REMAINING.md |
| `ddf2a15ce` | Remediate dependency chains and repair public record/credential controls | .gitattributes audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md dashboard/package.json |
| `9a8626e08` | F-149+F-150: the repo-wide lint gate and the package-ownership gate now tell the | audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md audit-2026-10/codemod_ink_literals.py audit-2026-10/codemod_same_role_tint.py |
| `d896cde3d` | F-111: the dark subtrees follow the theme — owner ruling executed across chart | audit-2026-10/HANDOVER.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/REMAINING.md docs/FRONTEND_COLOUR_DEBT.json |
| `11fc8798d` | WP-10: saved views reach the blotter — the verdict was GO, and the UI half lan | audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md audit-2026-10/build_remaining.py |
| `4d735c6bf` | Density: the blotter's banked spacing literals become ultra-exact role tokens | docs/FRONTEND_SIZE_DEBT.json docs/audit/CORRECTION_REGISTER.md frontend/src/components/panels/PositionsTable.tsx scripts/correction_register.py |
| `1707e3a31` | Light mode: one theme authority — Settings Appearance drives ThemeContext | docs/FRONTEND_COLOUR_DEBT.json frontend/src/components/ThemeContext.tsx |
| `fc6cc39e4` | Light mode completeness: the last deliberately-dark surfaces follow the theme | audit-2026-10/codemod_dark_grounds.py audit-2026-10/dark_grounds_map.json docs/FRONTEND_COLOUR_DEBT.json docs/REGISTRY.toml |
| `4ecc17fbd` | backtest: run ALL available symbols (owner directive 2026-10-15) | api/backtesting.py tests/system/test_production_wiring.py |
| `2cf0811c8` | handover: night checkpoint — all-symbols backtest landed, gate traps recorded | docs/audit/FRONTEND_HANDOVER.md |
| `a77b3739f` | live page sweep: every routed page rendered against the live backend | frontend/src/pages/settings/PrivacySection.tsx |
| `74b1d5a10` | Master Control + Orders operate live; internal links navigate client-side | frontend/src/components/ai/TransparentOperatorPrototype.tsx frontend/src/components/panels/PositionsTable.tsx frontend/src/pages/AIIntelligence.tsx frontend/src/pages/LandingPage.tsx |
| `0812b0a5a` | handover: page-sweep + operate-live checkpoint — items 1 and 3 substantially d | docs/audit/FRONTEND_HANDOVER.md |
| `0a1c51b04` | operate-live: hubs, AI operations, and all 53 Settings tabs — proven, and quie | frontend/src/pages/superadmin/ui.tsx frontend/src/test/master_control_operates_live.test.tsx |
| `44e9b52a4` | handover addendum: queue item 3 closed; detail-route fixture honestly blocked | docs/audit/FRONTEND_HANDOVER.md |
| `ee0141534` | AI Command Center made real; MA crossover confidence dead-lock fixed; zero-signa | frontend/src/pages/AIAssistant.tsx frontend/src/pages/AIIntelligence.tsx strategies/ma_crossover.py |
| `1c9c94313` | handover: AI hub reality pass, MA dead-lock, zero-signal honesty — next agent' | docs/audit/FRONTEND_HANDOVER.md |
| `018a4e3e0` | every AI surface identifies itself as AI, with the measured route beside its nam | frontend/src/pages/AIAssistant.tsx frontend/src/pages/AIChartDashboard.tsx frontend/src/pages/AICore.tsx frontend/src/pages/AIIntelligence.tsx |
| `841ceb25b` | handover: AI identity addendum + the test-double trap that cost this round | docs/audit/FRONTEND_HANDOVER.md |
| `3d715d8a4` | ai hub: one console, nineteen real routes — the megapage is split, and the con | audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md frontend/src/pages/AIIntelligence.tsx frontend/src/test/ai_command_center_operates_live.test.tsx |
| `3eb10b4aa` | ai hub: the action lifecycle and the trust surface — two more workspaces, both | audit-2026-10/HANDOVER.md frontend/src/App.tsx frontend/src/pages/intelligence/console.tsx frontend/src/pages/intelligence/workspaceRoutes.tsx |
| `34b314e78` | A job now carries the identity of the code that will run it | .pre-commit-config.yaml ai/job_runner_client.py api/ai_core_jobs.py audit-2026-10/HANDOVER.md |
| `aaa64a025` | The seven workspaces drill down, and the ratchet that measures it is wired | docs/GATE_EVIDENCE.toml frontend/src/pages/intelligence/console.tsx frontend/src/pages/intelligence/workspaces/AgentsWorkspace.tsx frontend/src/pages/intelligence/workspaces/CapabilitiesWorkspace.tsx |
| `1726f6594` | Handover §0.12 — the drill-down checkpoint, including the full suite that did | audit-2026-10/HANDOVER.md |
| `33da16a1c` | Handover §0.12 records the live console sweep that the checkpoint actually ran | audit-2026-10/HANDOVER.md |
| `62a015496` | The skill ledger was still binding a strategy that changed six commits earlier | .secrets.baseline docs/GATE_EVIDENCE.toml docs/ai/MASTER_OUTSTANDING.md ml/component_skill_ledger.json |
| `9daa1fd85` | The readiness probe stops contradicting the startup gate (F-34) | audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md |
| `54a0e92fc` | F-50's residue is measured: 6 readers fabricate an empty list and 21 endpoints c | audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md |
| `dff2c3106` | A superadmin control with no store no longer reports that it acted (F-50, writer | .secrets.baseline audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md |
| `404805693` | Handover §0.16 carries the live evidence, and the kill-switch latch it left beh | audit-2026-10/HANDOVER.md |
| `874d0ad98` | F-50 reader half: a read that failed is not an empty answer, and the census that | api/superadmin/_store.py api/superadmin/compliance.py api/superadmin/gdpr.py api/superadmin/reporting.py |
| `2eb7ae9b2` | Handover §0.17 carries the live confirmation of the reader half | audit-2026-10/HANDOVER.md |
| `1c763ed92` | Every traded symbol has a long history now — and the run says which kind it is | api/backtesting.py audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md tests/unit/test_bug_fixes_session3.py |
| `0c1d66461` | The requested window is honoured on the committed path too, and the live proof i | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md backtesting/symbol_history.py tests/unit/test_every_traded_symbol_has_a_long_history.py |
| `b3e9ed408` | Every page offers every traded symbol, and the price channel can send them | .pre-commit-config.yaml api/ws_live.py audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md |
| `bd913d7fe` | Every symbol's regime is its own, and the AI core can finally reach the models | ai/awareness/watchers.py ai/departments/__init__.py ai/job_runner_client.py api/ai_core_jobs.py |
| `5b21ab80c` | Record what the frontend was actually re-verified at in this checkpoint | audit-2026-10/HANDOVER.md |
| `504f5674c` | Repair the journal contract on a clean checkout; close F-202, F-203, F-204 | api/journal.py audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md |
| `f7c2cf580` | Stage bounded animation contracts and renderer supervision | CLAUDE.md docs/GATE_EVIDENCE.toml |
| `97e272e9f` | Map Bops capabilities to HOPEFX evidence and remaining work | CLAUDE.md |
| `4ef048bb3` | Fence cancelled speech and record active gold presence scope | CLAUDE.md docs/GATE_EVIDENCE.toml frontend/src/hooks/useVoice.ts |
| `15ed30ab4` | Document hybrid adaptive model routing and warm-pool delivery | ARCHITECTURE.md CLAUDE.md |
| `894df5667` | Fold main, PR #386 and PR #385 into the owner's newest arc; clear every gate red | .secrets.baseline ai/media/scene.py ai/media/supervisor.py api/data_layer.py |
| `003d8afb8` | docs: register whole application Arena repair directive | docs/REGISTRY.toml |
| `ca0771ac4` | Record the thirteenth checkpoint: the fold, the recycle, and the recovery recipe | audit-2026-10/HANDOVER.md |
| `3c5b3314b` | docs: register 50 product dashboard research | docs/REGISTRY.toml |
| `c93cd3c5d` | Link the standing directive into the backlog and record the verified live pass | audit-2026-10/HANDOVER.md audit-2026-10/IMPLEMENTATION-BACKLOG.md |
| `a66b8b7ae` | Close the job console's loop: the runner's own history, and artifacts you can re | ai/job_runner_client.py ai/policy/roles.py api/ai_core_jobs.py audit-2026-10/FINDINGS.md |
| `329fac914` | Apply the handed-over Replay repair: the page shows its own result, or says it f | audit-2026-10/FINDINGS.md frontend/src/pages/ReplayPage.tsx frontend/src/test/replay_empty_state_and_failures.test.tsx frontend/src/test/the_console_shows_the_runners_own_history.test.tsx |
| `3b152c4d5` | Record the fifteenth checkpoint: F-201 settled by measurement, the console's loo | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md |
| `227163a3f` | Fix the Jobs workspace crash: the console read four fields the runner has never  | audit-2026-10/FINDINGS.md frontend/src/hooks/useApi.ts frontend/src/pages/intelligence/workspaces/JobsWorkspace.tsx frontend/src/test/the_console_shows_the_runners_own_history.test.tsx |
| `6b07ae019` | Make the capability policy apply to every agent, and stop the bus authorising it | ai/departments/__init__.py core/ai_tool_permissions.py scripts/pre_commit_coverage.py |
| `cdc6ae3e3` | Derive the permitted instruments from one catalogue, so nine symbols stop being  | .env.example api/auth.py api/trading.py tests/unit/test_instrument_allowlist_agrees.py |
| `657256ed6` | Document the fifth reference, the checkpoint's evidence, and the checks that wer | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/REMAINING.md |
| `3d6bbab37` | Record the live allowlist proof, and land the coverage budget the first commit d | audit-2026-10/HANDOVER.md scripts/pre_commit_coverage.py |
| `c8f0f4284` | Tell the truth in the chart's empty state, and stop the AI banner squeezing its  | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md frontend/src/components/ai/AISurfaceBanner.tsx |
| `e773a9088` | Stop handing the contaminated history to every job that does not pin one | ai/hub/kit_verifier.py audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md |
| `60ded4a5f` | Let the dashboard's figures answer where they are asked | audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md frontend/src/index.css frontend/src/pages/Dashboard.tsx |
| `3ac11634d` | Score the operating-page test so deliberate navigation is not called a defect | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md |
| `d2f910406` | Record the sixth reference as an AI-Hub composition standard, not a template | AGENTS.md CLAUDE.md audit-2026-10/IMPLEMENTATION-BACKLOG.md docs/REGISTRY.toml |
| `76be82371` | Make /nuclear say what it knows and stop it claiming what it does not | .gitignore audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md |
| `c4c8a6bf8` | Make the World Monitor card say what it can see, and write down what "ahead" mea | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md docs/ai/REFERENCE_INTEGRATION_POLICY.md |
| `7797388fd` | Derive the nuclear page's header badge from the same rule as its bar | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md frontend/src/pages/NuclearDashboardPage.tsx |
| `9f4859f3b` | Derive the P&L equity badge from the read that happened | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md frontend/src/pages/PnLDashboard.tsx |
| `49df7ff2d` | Derive the AI hub's authority map from the server, not from a constant | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md docs/ai/REFERENCE_INTEGRATION_POLICY.md |
| `aebfa394b` | Close the seven sweep failures at their causes, not by relaxing the gates | audit-2026-10/REMAINING.md audit-2026-10/build_remaining.py audit-2026-10/redis_protocol_standin.py backtesting/symbol_history.py |
| `ac4f0ea77` | Rewrite the leaderboard and deployment tests to the rules they now guard | audit-2026-10/HANDOVER.md audit-2026-10/source/write-route-reachability.json tests/unit/test_db_store_keys.py tests/unit/test_deployment_identity.py |
| `18699372c` | Derive the last two liveness labels, and record the zeros next to one of them | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md frontend/src/components/panels/NewsTicker.tsx |
| `c9ac9169a` | fix(superadmin): a figure no source answered for is an em dash and a reason | api/superadmin/overview.py audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md |
| `c73c41d57` | fix(ai-core): derive the defensive strip's claims from its payload | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md frontend/src/components/ai/DefensiveIntelligencePanel.tsx |
| `3fe2ce46b` | docs(handover): resolve the /ai-core dark-vs-light observation | audit-2026-10/HANDOVER.md |
| `ee965aaf4` | feat(ui): a drill-down that reaches five levels, on the page it belongs to | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md frontend/src/hooks/useApi.ts |
| `d88f08467` | feat(portfolio): the open book as records, and an endpoint that stops calling th | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md |
| `78b71f0a3` | feat(orders): the book, its decisions, and a ticket that shows its own record | api/trading.py audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md |
| `05a0b2594` | feat(dashboard): the desk as records, and a drill that ends in the payload | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md audit-2026-10/browser/orders-workspace-proof.mjs |
| `f5d9c164f` | feat(operations): the control plane operates, and the order path agrees | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md |
| `5b10317ee` | feat(analytics): the curve as records, and a null ratio that says why | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md frontend/src/pages/Hub.tsx |
| `a7e02e112` | feat(watchlist): the board edits itself, and a first add keeps the board | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md frontend/src/hub/spatial/SpatialScene.tsx |
| `0c549ec66` | feat(alerts): rules as records that act, and a scene that paints its first recor | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md frontend/src/hooks/useApi.ts |
| `7b779e310` | fix(trading): /trading renders the terminal in place instead of redirecting | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md frontend/src/App.tsx |
| `25825c8ed` | feat(wallet): the ledger is silent, and the board says so | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md frontend/src/components/system/AlertsWorkspace.tsx |
| `6281e13c4` | feat(intelligence): the console opens on its nine sources | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md frontend/src/hub/spatial/SpatialScene.tsx |
| `ed8ca48b3` | feat(pnl): the engine has not started, and the board says what that means | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md frontend/src/pages/PnLDashboard.tsx |
| `75e3f06f6` | feat(replay): the sessions the endpoint returned are the sessions the board show | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md frontend/src/pages/ReplayPage.tsx |
| `dd10a2105` | feat(settings): twelve stored objects, and a control that acts where it stands | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md frontend/src/hub/spatial/SpatialScene.tsx |
| `006d22706` | fix(routes): /superadmin serves the console instead of rewriting the address | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md |
| `f23e08584` | docs(audit): sixteen proofs in one pass, 83 checks, zero failures | audit-2026-10/HANDOVER.md |
| `e7dadfd83` | feat(master-control): the control room states the gate and names every refusal | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md audit-2026-10/browser/proof-run-2026-10-17.txt |
| `69b9e29ec` | fix(orders): one reader for the book, and a suite that can see it | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md frontend/src/components/trading/OrderAttemptTrail.tsx |
| `e25dffd38` | feat(nuclear): one board for two risk feeds, and a chart that states its absence | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md frontend/src/features/chart-bot/components/NuclearCandleChart.tsx |
| `622aa19aa` | docs(nuclear): the eighteenth proof, and the suite's flake named | audit-2026-10/HANDOVER.md audit-2026-10/browser/proof-run-2026-10-17.txt |
| `50a650c39` | feat(correlation): an unavailable report is not a trading direction | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md audit-2026-10/browser/proof-run-2026-10-17.txt |
| `7d789415a` | docs(correlation): the full suite after the board | audit-2026-10/HANDOVER.md |
| `a70f133de` | feat(spatial): the drill-down's ceiling was the payload's shape, not the work | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md audit-2026-10/browser/proof-run-2026-10-17.txt |
| `4af78c63e` | Five more surfaces on the generic board; stop provenance borrowing | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md audit-2026-10/browser/proof-run-2026-10-17.txt |
| `6382d2c0f` | Serve the real pricing page; give the public pages a record and a word for "no" | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md audit-2026-10/browser/proof-run-2026-10-17.txt |
| `a150181b1` | F-262..F-265: one read, many surfaces — the board stops needing wiring | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md audit-2026-10/browser/proof-run-2026-10-17.txt |
| `4fd54b17a` | F-266 (F-35): a door says where it goes | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md frontend/src/components/sidebar/Sidebar.tsx |
| `020d4b692` | F-267 (F198): the last unreachable page — /mobile | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md audit-2026-10/browser/live-board-proof.mjs |
| `4ae06a234` | F-268: /backtest and /walk-forward open the reads they are built on | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md audit-2026-10/browser/live-board-proof.mjs |
| `ee7301c9d` | docs: record the full-suite result for F-267 and F-268 (4 846 · 4 819 passed · | audit-2026-10/HANDOVER.md |
| `91b59b6bf` | F-269: transparency, observability, TCA and copy-trading open their own telemetr | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md audit-2026-10/browser/live-board-proof.mjs |
| `8a35fab1d` | F-270: four more pages open the reads behind their figures (/academy, /prop-firm | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md audit-2026-10/browser/live-board-proof.mjs |
| `c12099ee3` | F-271: the board every page gets without writing one | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md audit-2026-10/browser/proof-run-2026-10-17.txt |
| `1a9857191` | Fix AI Hub voice lifecycle and document Stage B review | docs/REGISTRY.toml docs/ai/ACTIVE_PRESENCE_VOICE_HANDOFF.md docs/ai/MASTER_OUTSTANDING.md frontend/src/hooks/useVoice.ts |
| `cec03b75a` | F-272: the whole application measured at once — 98 routes, 96 boards, none bli | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md audit-2026-10/browser/proof-run-2026-10-17.txt |
| `e7df356e8` | F-273: the assistant that is actually on the page | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md audit-2026-10/browser/proof-run-2026-10-17.txt |
| `4a30d8e60` | F-35, F-274..F-276: the doors that could not be relabelled now act in place | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md audit-2026-10/browser/presence-dock-proof.mjs |
| `67bf1bbba` | F-286: the census gains a rule, the record gains a size, the alerts gain names | audit-2026-10/FINDINGS.md audit-2026-10/browser/drilldown.mjs audit-2026-10/browser/score-drilldown.py frontend/src/pages/PriceAlerts.tsx |
| `8d3cee8fa` | F-277..F-283: the census sees a field, the order names its gate, four pages open | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md docs/audit/CORRECTION_REGISTER.md |
| `54e948701` | Add bounded temporary chat subagents through the existing tool runtime | ARCHITECTURE.md CLAUDE.md ai/departments/__init__.py ai/tools/bus.py |
| `7272ec5c3` | F-285: every door names its page; the record pages are proven in a browser | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md audit-2026-10/browser/compact-drilldown.py |
| `3da72ad8d` | Fix Stage B prototype fixture markup | docs/ai/prototypes/stage-b-gold-head/index.html docs/audit/FRONTEND_HANDOVER.md |
| `7c18fbfc6` | The census stops calling working controls dead, and every one of them answers in | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/REMAINING.md audit-2026-10/browser/score-drilldown.py |
| `d5373fde5` | Three hubs become workspaces, and the API surface gets a census | audit-2026-10/HANDOVER.md audit-2026-10/depth/per-page.tsv audit-2026-10/source/write-route-reachability.json frontend/src/components/system/PayloadWorkspace.tsx |
| `314af6fdf` | The workspaces say what they read, and the page audit's last floors close | audit-2026-10/FINDINGS.md audit-2026-10/HANDOVER.md audit-2026-10/anatomy/superadmin.json audit-2026-10/depth/SUMMARY.md |

OBSOLETE (all conflict files absent on the tip): `ea977af1b`, `636394ecb`, `a67375542`, `a1b574dce`, `d2c08329f`, `f34c465fc`, `4bebd127f`, `173592fe2`, `26e62d0c7`, `c73d86682`, `f1ff33e0b`, `e1f9f78a4`

## pr/* refs

Archive tag suggestion per ref: `archive/pr-<n>-2026-11-12`.

Fully in the branch/main (no action): pr/395 (17 patches patch-equivalent), pr/414 (68 patches, ancestors), pr/393, pr/396, pr/411 (lockfile patches empty on the tip).

| Ref | Patch | Class | Subject | Files | Command / forecast |
|---|---|---|---|---|---|
| pr/302 | `ea368c3a3` | CONFLICT | chore(deps-dev): bump browserslist from 4.28.2 to 4.28.9 in /dashboard | dashboard/package-lock.json  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/304 | `24402c1f6` | CONFLICT | chore(deps-dev): bump browserslist from 4.28.2 to 4.28.9 in /frontend | frontend/package-lock.json  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/305 | `4be0c27c9` | APPLIES | chore(deps): update joblib requirement from >=1.3.0 to >=1.5.3 | requirements-ci.txt requirements.txt  | `git cherry-pick 4be0c27c907911378f1e00f8a9dc803c8cabc59a` (applies cleanly) |
| pr/305 | `14acff5c4` | CONFLICT | chore(deps): bump quickfix from 1.15.1 to 1.16.0 | requirements.txt  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/305 | `d4482fbc9` | CONFLICT | chore: regenerate requirements.lock | requirements.lock  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/305 | `3c873e987` | CONFLICT | chore: regenerate requirements.lock | requirements.lock  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/307 | `fc79557ee` | APPLIES | chore(deps): update stripe requirement from >=7.0.0 to >=15.5.1 | requirements-ci.txt requirements.txt  | `git cherry-pick fc79557eed6f5a274af45d239ad96aabd836e011` (applies cleanly) |
| pr/307 | `149c6298e` | CONFLICT | chore(deps): bump quickfix from 1.15.1 to 1.16.0 | requirements.txt  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/307 | `fee4ce93b` | CONFLICT | chore: regenerate requirements.lock | requirements.lock  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/307 | `3d14dd2f3` | CONFLICT | chore: regenerate requirements.lock | requirements.lock  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/308 | `d4a48be7a` | CONFLICT | chore(deps): bump the frontend-deps group across 1 directory with 31 u | frontend/package-lock.json frontend/package.json  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/309 | `830326b19` | CONFLICT | chore(deps): bump the dashboard-deps group across 1 directory with 13  | dashboard/package-lock.json dashboard/package.json  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/310 | `3a78a47c2` | APPLIES | chore(deps): update statsmodels requirement from >=0.14.0 to >=0.14.6 | requirements-ci.txt requirements.txt  | `git cherry-pick 3a78a47c2ba78dca95d14fb5e87484e10e91b3a5` (applies cleanly) |
| pr/310 | `4c4065a67` | CONFLICT | chore(deps): bump quickfix from 1.15.1 to 1.16.0 | requirements.txt  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/310 | `5eac0d054` | CONFLICT | chore: regenerate requirements.lock | requirements.lock  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/310 | `4bdfbfbc2` | CONFLICT | chore: regenerate requirements.lock | requirements.lock  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/312 | `f1932ff47` | CONFLICT | Install and configure Vercel Speed Insights | frontend/package-lock.json frontend/package.json  | conflicts: port by hand |
| pr/313 | `6695fa53e` | CONFLICT | Install Vercel Web Analytics | dashboard/package-lock.json dashboard/package.json frontend/package-lock.json frontend/package.json  | conflicts: port by hand |
| pr/330 | `4f11b1a93` | CONFLICT | chore(deps-dev): bump baseline-browser-mapping in /dashboard | dashboard/package-lock.json  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/331 | `49083892e` | CONFLICT | chore(deps-dev): bump baseline-browser-mapping in /frontend | frontend/package-lock.json  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/332 | `a526675b1` | CONFLICT | chore(deps-dev): bump browserslist from 4.28.2 to 4.29.0 in /dashboard | dashboard/package-lock.json  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/333 | `f5886c1e9` | CONFLICT | chore(deps-dev): bump browserslist from 4.28.2 to 4.29.0 in /frontend | frontend/package-lock.json  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/334 | `9fce8c27e` | CONFLICT | chore(deps-dev): bump vitest from 4.1.6 to 5.0.1 in /frontend | frontend/package-lock.json frontend/package.json  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/336 | `42eed5708` | CONFLICT | chore(deps): bump @xmldom/xmldom from 0.9.10 to 0.9.12 in /mobile-app | mobile-app/package-lock.json  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/337 | `39486d453` | CONFLICT | chore(deps): bump js-yaml from 4.3.1 to 4.3.2 in /mobile-app | mobile-app/package-lock.json mobile-app/package.json  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/338 | `a82d366b6` | CONFLICT | chore(deps): bump joi from 17.13.4 to 17.13.8 in /mobile-app | mobile-app/package-lock.json  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/344 | `53dc01641` | CONFLICT | chore: regenerate requirements.lock | requirements.lock  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/345 | `53dc01641` | CONFLICT | chore: regenerate requirements.lock | requirements.lock  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/346 | `53dc01641` | CONFLICT | chore: regenerate requirements.lock | requirements.lock  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/347 | `b92c0c09c` | CONFLICT | chore(deps): bump the frontend-deps group across 1 directory with 30 u | frontend/package-lock.json frontend/package.json  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/352 | `49d327ac1` | CONFLICT | chore(deps): bump pyjwt | requirements-ci.txt requirements.txt  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/353 | `53dc01641` | CONFLICT | chore: regenerate requirements.lock | requirements.lock  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/364 | `ffe3ba340` | CONFLICT | build(deps): bump brace-expansion from 5.0.9 to 5.0.12 in /mobile-app | mobile-app/package-lock.json mobile-app/package.json  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/365 | `9060e0212` | CONFLICT | build(deps): bump axios from 1.18.1 to 1.20.0 in /mobile-app | mobile-app/package-lock.json mobile-app/package.json  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/366 | `783a34052` | CONFLICT | build(deps): bump source-map-js from 1.2.1 to 1.2.2 in /mobile-app | mobile-app/package-lock.json  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/367 | `627033706` | CONFLICT | build(deps): bump shell-quote from 1.10.0 to 1.12.0 in /mobile-app | mobile-app/package-lock.json  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/368 | `b52c50a5a` | CONFLICT | build(deps): bump compression from 1.8.1 to 1.8.2 in /mobile-app | mobile-app/package-lock.json  | dependency bump on a base 1.7k-2.6k commits old; regenerate (re-run dependabot / `scripts/refresh_security_lock.py`) rather than cherry-pick |
| pr/390 | `ce40a23a5` | CONFLICT | fix: require human authorization for model promotion | api/ml_ops.py  | conflicts: port by hand |
| pr/392 | `d3e894492` | CONFLICT | F-75: the operator surface gets its authorized action path — request,  | api/superadmin/trading_interventions.py audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md  | conflicts: port by hand |
| pr/392 | `8c29b5d4e` | CONFLICT | F-76: the AI Hub's tool surface stops reporting a denial as a success | audit-2026-10/FINDINGS.md  | conflicts: port by hand |
| pr/392 | `daf6eb51f` | CONFLICT | WP-10 (backend): saved views, and the counts-match-the-scope rule as a | api/trading.py audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md  | conflicts: port by hand |
| pr/392 | `a48dd97fc` | CONFLICT | docs: WP-10's landed commit reference is daf6eb5, not the placeholder  | audit-2026-10/IMPLEMENTATION-BACKLOG.md  | conflicts: port by hand |
| pr/392 | `719ccc98d` | CONFLICT | WP-10 (review surface): traversed, with the counts rule read back from | audit-2026-10/FINDINGS.md audit-2026-10/bootstrap.sh audit-2026-10/browser/wp10-inject-ui-defects.py audit-2026-10/browser/wp10-traverse.mjs  | conflicts: port by hand |
| pr/392 | `ca0ae70c3` | CONFLICT | WP-07 step 3 (review surface): the evidence inspector, and the hop the | audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/bootstrap.sh audit-2026-10/browser/wp07-inject-ui-defects.py  | conflicts: port by hand |
| pr/392 | `a690cb409` | CONFLICT | F-77: the pre-trade decision now outlives the response it was made in | api/trading.py audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/bootstrap.sh  | conflicts: port by hand |
| pr/392 | `943e21010` | CONFLICT | F-77 verification: the reads now have a reachability control, and the  | audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/design/f77-injected-defects.json  | conflicts: port by hand |
| pr/392 | `7038da9a3` | CONFLICT | F-55 residue: the audit's own tools are inside the undefined-name swee | tests/unit/test_no_module_uses_an_undefined_name.py  | conflicts: port by hand |
| pr/392 | `2fce5203e` | CONFLICT | F-78: the highest-risk actions are authorized by a proof of the person | api/superadmin/step_up.py audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/bootstrap.sh  | conflicts: port by hand |
| pr/392 | `bddec09ed` | CONFLICT | F-79: what a screen can reach is measured now, and the measurement fou | audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/bootstrap.sh audit-2026-10/design/reachability-injected-defects.json  | conflicts: port by hand |
| pr/392 | `7ea950913` | CONFLICT | The audit's own work, served by the platform it audits (F-80) | audit-2026-10/FINDINGS.md audit-2026-10/bootstrap.sh audit-2026-10/browser/audit-progress-render.mjs audit-2026-10/design/review-surface-injected-defects.json  | conflicts: port by hand |
| pr/392 | `bad54f906` | CONFLICT | Readiness follows the auth store, and the 503 names it (F-33, part) | audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/bootstrap.sh audit-2026-10/design/f33-injected-defects.json  | conflicts: port by hand |
| pr/392 | `9e159a783` | CONFLICT | Stop lying at shutdown, meter work instead of bytes (F-81, F-82, F-83) | api/ws_live.py audit-2026-10/DEVICE_GEO_FRAMEWORK_2026-10-13.md audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md  | conflicts: port by hand |
| pr/392 | `3651156d1` | CONFLICT | The revocation store opens the deployment's Redis, or nothing (F-33, s | audit-2026-10/FINDINGS.md audit-2026-10/bootstrap.sh audit-2026-10/inject_f33_defects.py auth/service.py  | conflicts: port by hand |
| pr/392 | `eb209add5` | CONFLICT | F-84 opened: the biometric authorization has no front end | audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md  | conflicts: port by hand |
| pr/392 | `e53074440` | CONFLICT | F-85: one artifact's verdict shape took the whole register page down | audit-2026-10/FINDINGS.md audit-2026-10/design/review-surface-injected-defects.json audit-2026-10/inject_review_surface_defects.py core/review_surfaces.py  | conflicts: port by hand |
| pr/392 | `2c8b75312` | CONFLICT | F-84: the step-up surface, driven end-to-end — and the two defects tha | audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/design/f84-browser-end-to-end.json audit-2026-10/design/f84-injected-defects.json  | conflicts: port by hand |
| pr/392 | `3a876e279` | CONFLICT | F-88, F-89: the sandbox recycle found two things the register had assu | audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/bootstrap.sh audit-2026-10/enrol_operator_2fa.py  | conflicts: port by hand |
| pr/392 | `b0f51ac6c` | CONFLICT | WP-12: restore the deleted prototype, make its control a real control | audit-2026-10/browser/prototype-inject-defects.py audit-2026-10/browser/wp07-inject-ui-defects.py audit-2026-10/browser/wp10-inject-ui-defects.py audit-2026-10/design/wp12-prototype-traverse-injected.json  | conflicts: port by hand |
| pr/392 | `b7cbac5e0` | CONFLICT | review surfaces: a control is a run that states its accounting, not a  | audit-2026-10/design/review-surface-injected-defects.json audit-2026-10/design/wp12-prototype-traverse-injected.json tests/unit/test_review_surfaces_are_served_in_the_app.py  | conflicts: port by hand |
| pr/392 | `baafe3ee6` | CONFLICT | audit instrument: four unrunnable instruments, and the stale inventory | audit-2026-10/analyze-anatomy.py audit-2026-10/analyze-drilldown.py audit-2026-10/browser/media-injection-control.py audit-2026-10/build-display-plan.py  | conflicts: port by hand |
| pr/392 | `215b87d83` | CONFLICT | audit-2026-10: ruff clean across the instruments, with behaviour held | audit-2026-10/analyze-anatomy.py audit-2026-10/analyze-drilldown.py audit-2026-10/build-display-plan.py audit-2026-10/build-page-spec.py  | conflicts: port by hand |
| pr/392 | `1742cb082` | CONFLICT | geospatial: the map and location surface an operator can reach | ai/policy/roles.py api/geospatial.py audit-2026-10/inject_geospatial_defects.py tests/unit/test_geospatial_surface_api.py  | conflicts: port by hand |
| pr/392 | `1721602c4` | CONFLICT | geospatial: the map screen, its live control, and the harnesses that c | audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/bootstrap.sh audit-2026-10/inject_geospatial_page_defects.py  | conflicts: port by hand |
| pr/392 | `3bc1297b8` | CONFLICT | F-93: an advanced order was reported as submitted while nothing held i | audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/bootstrap.sh execution/advanced_orders.py  | conflicts: port by hand |
| pr/392 | `75fc1d762` | CONFLICT | F-94: 33 call sites named a design token that is declared nowhere | audit-2026-10/FINDINGS.md audit-2026-10/bootstrap.sh audit-2026-10/design/type-token-injected-defects.json audit-2026-10/inject_type_token_defects.py  | conflicts: port by hand |
| pr/392 | `b50c712e1` | CONFLICT | F-95..F-97: the supervised-agent surface an operator can actually reac | api/safe_agent_platform.py audit-2026-10/bootstrap.sh audit-2026-10/inject_ai_operations_page_defects.py audit-2026-10/source/write-route-reachability.json  | conflicts: port by hand |
| pr/392 | `d700308f1` | CONFLICT | F-98: the replay session's own transport, and a ticket that lied twice | audit-2026-10/FINDINGS.md audit-2026-10/inject_replay_defects.py audit-2026-10/source/write-route-reachability.json frontend/src/index.css  | conflicts: port by hand |
| pr/392 | `8828ba02a` | CONFLICT | F-99: the app could not be rendered in a hosted preview | audit-2026-10/FINDINGS.md tests/unit/test_framing_is_named_never_widened.py  | conflicts: port by hand |
| pr/392 | `cbd01c830` | CONFLICT | F-43 + F-38: the neutral ramp follows the theme, and the palette clear | audit-2026-10/FINDINGS.md audit-2026-10/design/colour-token-injected-defects.json audit-2026-10/inject_colour_token_defects.py audit-2026-10/inject_ramp_render_defect.py  | conflicts: port by hand |
| pr/392 | `523c5cef1` | CONFLICT | F-100: the AI surface declared a ground it never painted | audit-2026-10/FINDINGS.md audit-2026-10/inject_ai_surface_defects.py frontend/src/index.css  | conflicts: port by hand |
| pr/392 | `2e4ee32de` | CONFLICT | F-101: the AA gate measured ten tokens; the palette renders words in s | audit-2026-10/FINDINGS.md audit-2026-10/contrast-audit.py audit-2026-10/inject_text_token_defects.py frontend/src/index.css  | conflicts: port by hand |
| pr/392 | `0e338a5fb` | CONFLICT | F-102, F-103, MC-20: the AI ramp, the literal dark surfaces, and an in | audit-2026-10/FINDINGS.md audit-2026-10/design/colour-token-injected-defects.json audit-2026-10/inject_colour_token_defects.py docs/FRONTEND_COLOUR_DEBT.json  | conflicts: port by hand |
| pr/392 | `9b112bb8a` | CONFLICT | F-104, F-105, MC-20 re-applied: the terminal chrome family, the invisi | audit-2026-10/FINDINGS.md audit-2026-10/browser/contrast-rendered.mjs audit-2026-10/codemod_same_hue_chips.py audit-2026-10/design/colour-token-injected-defects.json  | conflicts: port by hand |
| pr/392 | `b9f21236b` | CONFLICT | F-106, F-107, F-108: the AI surface inherited a theme it does not use, | audit-2026-10/FINDINGS.md audit-2026-10/codemod_ink_literals.py audit-2026-10/codemod_same_hue_chips.py audit-2026-10/design/colour-token-injected-defects.json  | conflicts: port by hand |
| pr/392 | `bf1c2ea17` | CONFLICT | F-109: 87 inks sitting on a solid fill that is not their ground, --foc | audit-2026-10/FINDINGS.md audit-2026-10/browser/contrast-rendered.mjs audit-2026-10/codemod_ink_literals.py audit-2026-10/design/colour-token-injected-defects.json  | conflicts: port by hand |
| pr/392 | `628b0f5c6` | CONFLICT | F-110/F-111/F-112/F-113 — the light theme measures clean on all 12 foc | .gitignore audit-2026-10/FINDINGS.md audit-2026-10/codemod_ink_literals.py audit-2026-10/design/colour-token-injected-defects.json  | conflicts: port by hand |
| pr/392 | `e7cc4498e` | CONFLICT | F-117…F-121: reveal-pass measurement, the light theme's last ink failu | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/browser/contrast-rendered.mjs audit-2026-10/build_remaining.py  | conflicts: port by hand |
| pr/392 | `5a8865459` | CONFLICT | census instrument: scroll the element that actually scrolls; veil camp | audit-2026-10/browser/contrast-rendered.mjs audit-2026-10/codemod_status_palette.py audit-2026-10/codemod_veil_pins.py audit-2026-10/restore_border_veils.py  | conflicts: port by hand |
| pr/392 | `dfe47bdf9` | CONFLICT | F-122: 14 residual contrast rows fixed at the mechanism (light + dark) | frontend/src/components/FixApprovalQueue.tsx frontend/src/components/intelligence/MlSafetyStrip.tsx frontend/src/components/panels/LiveSignalFeed.tsx frontend/src/components/sidebar/Sidebar.tsx  | conflicts: port by hand |
| pr/392 | `1d172f1df` | CONFLICT | register: F-122 (the 21 measured rows, fixed) and MC-17 (the census th | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md  | conflicts: port by hand |
| pr/392 | `aa319270b` | APPLIES | the pulse animation was an ink change; a named keyframe and a workable | frontend/src/index.css frontend/src/pages/GeopoliticalRiskPage.tsx  | `git cherry-pick aa319270b38a960ec67ad6bfe33ca97ff48ffd2f` (applies cleanly) |
| pr/392 | `0f32c082c` | CONFLICT | register: F-122 re-measured clean; MC-17 result; MC-20 addendum (the c | audit-2026-10/FINDINGS.md  | conflicts: port by hand |
| pr/392 | `d815193ec` | CONFLICT | F-123: the dark theme's four root causes (24 measured rows) and the ro | frontend/src/components/panels/MacroCalendar.tsx frontend/src/pages/AuditLog.tsx frontend/src/pages/BotOperations.tsx frontend/src/pages/PricingPage.tsx  | conflicts: port by hand |
| pr/392 | `4f48a4e42` | CONFLICT | register: F-123 — the dark theme's four root causes behind 24 rows (65 | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md  | conflicts: port by hand |
| pr/392 | `06f1c1407` | CONFLICT | F-124 + F-125: the wildcard route's session, and 75 colours resolved a | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/codemod_module_scope_colors.py frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx  | conflicts: port by hand |
| pr/392 | `be4ebdfc7` | CONFLICT | register: F-124 verified by measurement; the light pass on the 13:17 b | audit-2026-10/FINDINGS.md  | conflicts: port by hand |
| pr/392 | `6f80d7550` | CONFLICT | F-126: the veil gate read one palette twice, and capped by the wrong t | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/codemod_same_role_tint.py frontend/src/components/FixApprovalQueue.tsx  | conflicts: port by hand |
| pr/392 | `e552f6bcc` | CONFLICT | F-103: 87 dark literals swept by role, and the var() fallback that was | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/codemod_theme_literals.py docs/FRONTEND_COLOUR_DEBT.json  | conflicts: port by hand |
| pr/392 | `08d535c5d` | CONFLICT | audit instruments: a census summariser, census provenance, and the gro | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/browser/summarise_census.py  | conflicts: port by hand |
| pr/392 | `61cb9f80e` | CONFLICT | evidence: keep the census artifacts, and measure F-33's residual | audit-2026-10/FINDINGS.md audit-2026-10/evidence/README.md audit-2026-10/evidence/dark97e.json audit-2026-10/evidence/dark97g.json  | conflicts: port by hand |
| pr/392 | `0457cafa5` | CONFLICT | F-103 closed: dark grounds and fixed-role rgba swept, 76 chip fills pi | api/health.py audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/codemod_dark_grounds.py  | conflicts: port by hand |
| pr/392 | `bc9775a64` | CONFLICT | F-126 accepted on build #8; F-127's re-measurement landed; the follow- | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/evidence/README.md audit-2026-10/evidence/dark97i.json  | conflicts: port by hand |
| pr/392 | `6f4655d4b` | CONFLICT | F-33 closed: 26 remaining REDIS_URL sites → 0, ratchet zero-tolerance | api/community_chat.py api/gateway.py api/notifications.py api/status.py  | conflicts: port by hand |
| pr/392 | `c1165c554` | CONFLICT | F-128/129/130: three live defects found while verifying F-47 — and fix | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/evidence/build10-chip-dark.json audit-2026-10/evidence/build10-chip-light.json  | conflicts: port by hand |
| pr/392 | `36fe30dcd` | CONFLICT | F-46 reconciled: verified fixed on the running platform, row closed | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md  | conflicts: port by hand |
| pr/392 | `67f1ca3f3` | CONFLICT | F-131…F-136: a page reading fields its API never sent, one flag with t | api/graphql_schema.py api/trading.py audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md  | conflicts: port by hand |
| pr/392 | `1297c4510` | CONFLICT | F-137 + MC-19/MC-20: the leaderboard ranks from the durable store, the | api/social_feed.py audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/depth/per-page.tsv  | conflicts: port by hand |
| pr/392 | `9dfaec125` | CONFLICT | The landing page draws, and a refusal is not a zero | api/backtesting.py audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/evidence/backtest-dark.json  | conflicts: port by hand |
| pr/392 | `b2e01d873` | CONFLICT | F-139: the landing page gets a command strip and a blotter that sorts | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/evidence/dashboard-strip-light.json frontend/src/components/dashboard/CommandStrip.tsx  | conflicts: port by hand |
| pr/392 | `13453e714` | CONFLICT | F-140: say which build is on screen, and finish the dashboard's visual | audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md frontend/src/pages/Dashboard.tsx  | conflicts: port by hand |
| pr/392 | `587c0d1ad` | CONFLICT | F-141/F-142: show real pre-trade limits, restore breach listening, pro | api/ws_live.py audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md audit-2026-10/analyze-ana(Remediate is not a valid attribute name: .gitattributes:12 | conflicts: port by hand |
| pr/392 | `b98d95bd5` | CONFLICT | F-41/F-143: make the trade blotter operable without broadening close s | CLAUDE.md audit-2026-10/FINDINGS.md audit-2026-10/IMPLEMENTATION-BACKLOG.md audit-2026-10/REMAINING.md  | conflicts: port by hand |
| pr/392 | `ddf2a15ce` | CONFLICT | Remediate dependency chains and repair public record/credential contro | .gitattributes audit-2026-10/FINDINGS.md audit-2026-10/REMAINING.md dashboard/package.json  | conflicts: port by hand |
| pr/392 | `a1e4036aa` | APPLIES | Include the attested private runtime in every fresh checkout | .gitignore  | `git cherry-pick a1e4036aa9101bf62a85646a1e503ac24795ab70` (applies cleanly) |
| pr/399 | `1a065a184` | CONFLICT | Ai gateway  (#398) | .gitignore .secrets.baseline ARCHITECTURE.md ai/agent/synthesis.py  | conflicts: port by hand |
| pr/402 | `79a40b45c` | CONFLICT | Ai mobile group (#401) | .gitignore .secrets.baseline ARCHITECTURE.md ai/agent/synthesis.py  | conflicts: port by hand |
| pr/403 | `7c999691d` | CONFLICT | AI chart proven  (#397) | .gitignore .secrets.baseline ARCHITECTURE.md ai/agent/synthesis.py  | conflicts: port by hand |
| pr/405 | `0cac25308` | CONFLICT | Lifecycle audit guidance  (#404) | .gitignore .pre-commit-config.yaml .secrets.baseline AGENTS.md  | conflicts: port by hand |

## Suggested archive tags (not created)

- `archive/pr-302-2026-11-12` for `pr/302`
- `archive/pr-304-2026-11-12` for `pr/304`
- `archive/pr-305-2026-11-12` for `pr/305`
- `archive/pr-307-2026-11-12` for `pr/307`
- `archive/pr-308-2026-11-12` for `pr/308`
- `archive/pr-309-2026-11-12` for `pr/309`
- `archive/pr-310-2026-11-12` for `pr/310`
- `archive/pr-312-2026-11-12` for `pr/312`
- `archive/pr-313-2026-11-12` for `pr/313`
- `archive/pr-330-2026-11-12` for `pr/330`
- `archive/pr-331-2026-11-12` for `pr/331`
- `archive/pr-332-2026-11-12` for `pr/332`
- `archive/pr-333-2026-11-12` for `pr/333`
- `archive/pr-334-2026-11-12` for `pr/334`
- `archive/pr-336-2026-11-12` for `pr/336`
- `archive/pr-337-2026-11-12` for `pr/337`
- `archive/pr-338-2026-11-12` for `pr/338`
- `archive/pr-344-2026-11-12` for `pr/344`
- `archive/pr-345-2026-11-12` for `pr/345`
- `archive/pr-346-2026-11-12` for `pr/346`
- `archive/pr-347-2026-11-12` for `pr/347`
- `archive/pr-352-2026-11-12` for `pr/352`
- `archive/pr-353-2026-11-12` for `pr/353`
- `archive/pr-364-2026-11-12` for `pr/364`
- `archive/pr-365-2026-11-12` for `pr/365`
- `archive/pr-366-2026-11-12` for `pr/366`
- `archive/pr-367-2026-11-12` for `pr/367`
- `archive/pr-368-2026-11-12` for `pr/368`
- `archive/pr-390-2026-11-12` for `pr/390`
- `archive/pr-392-2026-11-12` for `pr/392`
- `archive/pr-393-2026-11-12` for `pr/393`
- `archive/pr-395-2026-11-12` for `pr/395`
- `archive/pr-396-2026-11-12` for `pr/396`
- `archive/pr-399-2026-11-12` for `pr/399`
- `archive/pr-402-2026-11-12` for `pr/402`
- `archive/pr-403-2026-11-12` for `pr/403`
- `archive/pr-405-2026-11-12` for `pr/405`
- `archive/pr-411-2026-11-12` for `pr/411`
- `archive/pr-414-2026-11-12` for `pr/414`
- `archive/claude-hopefx-60-domain-register-2026-11-12`, `archive/claude-local-ci-2026-11-12`, `archive/claude-arena-60-domain-register-2026-11-12`, `archive/gh-pages-2026-11-12`
