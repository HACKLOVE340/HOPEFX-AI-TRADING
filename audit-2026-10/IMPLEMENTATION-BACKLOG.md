# HOPEFX — Combined implementation backlog

> **Cross-registry:** the AI Hub expansion work is registered in
> `audit-2026-10/AI-HUB-RECONCILIATION.md` — a 3 316-line specification that arrived in three commits
> (`4564391`, `aa82fc3`, `a22119a`), not implemented by this audit. Its baseline claims are measured
> there (233 declarations / 233 ids / 7 `consumer_evidence`, AST-confirmed), its phases E0-E6 are mapped
> onto these work packages, and **F3 (alert to incident to recovery) is named as the cheapest complete
> slice** because WP-12, the incident half, is landed and executed.

**What this is.** One ordered backlog built by merging three evidence sources:

| Source | What it contributes |
|---|---|
| `audit-2026-10/FINDINGS.md` (F-31…F-46, MC-1…MC-12) | Executed, reproducible measurements of *this* platform: what breaks, what is invisible, what redirects, what is unmeasured-but-rendered |
| `audit-2026-10/spec/DISPLAY-PLAN.md` (12 page classes, 64 panels), `spec/INSTITUTIONAL-PAGE-SPEC.md`, `spec/SCORECARD.md` | What each surface should show, and the endpoints that would feed it (every citation validated against `api-inventory.json`) |
| `audit-2026-10/HOPEFX_100_Platform_Research_Findings_2026-10-12.md` (100 product records, C01–C18) | Complementary interface patterns to select *from*, with each pattern's own evidence class and limitation |

**Authority order when the three disagree** (stated once, applied throughout):

1. **Current code at the pinned commit, read or executed now** — beats any document, including this one.
2. **Runtime evidence** produced by a committed instrument beats a source reading; a source reading beats a
   vendor description.
3. `AGENTS.md` rules and `docs/ai/specs/GROUP4_CONSTITUTION.md` (T0, INV-01…21) beat everything, including
   this backlog. Where a work package would violate one, it says so and stops.

**Non-negotiables carried into every package below** (they are not repeated per row):
preserve existing functionality (nothing is removed — the research preserves public/community/education/
support/billing/identity flows, and the audit's instruction is "do not remove; add");
no new real-money path, no live-trading enablement, no broker credential use, no deployment, no model
promotion; every package that touches a control ships **evidence it can fail** (rule 1) and every
package that shows a number says `unmeasured` rather than `0` (rule 2).

**Status legend.** `LANDED` = implemented and tested in this session, with the commit in the evidence
row. `READY` = fully specified, small, and safe to start now. `NEEDS-DESIGN-APPROVAL` = a flow-prototype
approval surface must exist first (`flow-by-flow` rule 5: major UI/UX changes are not implemented before
that surface, and "questions forbidden" is not approval). `NEEDS-OWNER` = a decision or a cost that this
audit cannot take. `DEFERRED` = real, but not reachable in this environment.

---

## 1. Conflicts found between the sources — and how each was resolved

These are the places where the research packet, the existing repository documentation, or this audit
disagreed. Each resolution is stated with what was actually checked.

| # | Conflict | Resolution | Basis |
|---|---|---|---|
| X1 | **F-44 said "no page links to a record's own page: 0 of 96 routes".** The research's C08/C11 and §6 assume a record inspector does not exist yet. | **F-44 is revised (MC-13).** `/positions/:id` **is** linked — from `components/panels/PositionsTable.tsx:458` and `pages/Dashboard.tsx:353`. What is true: with this paper account empty, neither row renders, so the capture found **zero record-level links except the broken `/profile/undefined`**. The design gap is narrower and different: only **2 of 97 routes are parameterised** (`/positions/:id`, `/profile/:id`), **no** orders/trades/signals/instrument route exists, and the one inbound link that *did* render was wrong. | `links/links.json` (all 96 pages), `anatomy/superadmin.json` (`/orders` `empty_state: true`, `/dashboard` `table_rows: 2`), source at `PositionsTable.tsx:458`, `Dashboard.tsx:353`, `App.tsx:578` |
| X2 | **The research packet's §10A finding "light-theme financial values have low contrast, ≈1.25:1"** vs this audit's F-43 (`#e8e6e1` on ground, 1.10–1.25:1, 1 016 confirmed elements). | **Same defect, independently reproduced twice, from two harnesses** (their fixture runtime; this audit's rendered-computed-style capture over 96 routes plus the pixel-sampled pass). They also reached this audit's open question independently: the heading's ancestors are transparent, which is why F-43 records the exact composition as a **labelled hypothesis** (a `filter`/blend on an ancestor) rather than asserting an alpha source. | Research §10A; `colour/contrast-rendered.json`; `colour/ground-sampling.json` |
| X3 | **`scripts/frontend_colour_ratchet.py`'s rationale says the light/dark toggle "saves the preference and changes nothing"**, and `CLAUDE.md` repeats the 189-literal residual. | **The toggle is no longer inert** — `index.css` defines `:root, [data-theme="dark"]` and a `:root[data-theme="light"]` block (its own comment records the repair: "there was no `[data-theme="dark"]` block"). What remains true is the *literal* debt the ratchet counts (1 516, may only fall) **and** a second mechanism the ratchet does not count at all: Tailwind's fixed palette classes. So F-43 does not duplicate the ratchet — it covers the mechanism outside it. | `frontend/src/index.css` (theme blocks), `docs/FRONTEND_COLOUR_DEBT.json` (`_total: 1516`), `scripts/frontend_colour_ratchet.py:94` (hex-only regex) |
| X4 | **The research's build-blocker finding (TS2345 in `AIChat.tsx:344-345`)** vs this audit's F-31. | **Identical, down to the line numbers** — and the fix they propose is the one implemented here: preserve context *and* cancellation, then require the production build to pass. | Research §10A; `AIChat.tsx:325-345`; `useApi.ts:1802` (`send` has 5 params, `stream` has 7) |
| X5 | **The research's "unavailable performance becomes zero"** (`Portfolio.tsx` `?? 0`) vs this repository's own stated rule ("an unmeasured value is absent, never zero") and the repo's own reference page, which implements it. | **The repository is right and `Portfolio.tsx` is the outlier.** `PositionDetail.tsx`'s header says money is "derived from the server's own numbers or shown as absent — never as zero"; `Portfolio.tsx:141-191` renders twelve zero-defaults. This is a rule violation in shipped code, not a style preference. | Research §10A; `AGENTS.md` rule 2; `PositionDetail.tsx` (module docstring); `Portfolio.tsx:141-191` |
| X6 | **Research C01/C03/C04 (workspaces, layout lock, dock/resize)** vs this audit's DISPLAY-PLAN, which also proposes workspace-level composition. | **Do not duplicate.** `frontend/src/hub/workspace.ts`, `workspaceStore.ts`, `panelSchema.ts`, `layoutStrategy.ts` already exist and are covered by their own tests. The audit's DISPLAY-PLAN panels are therefore expressed as *content* to add to the existing engine, not as a new engine; any package that would build a second workspace is rejected. | Research §3 (baseline table, source-verified); `frontend/src/hub/*` |
| X7 | **Research C17/density** vs this audit's "depth is too low" verdict. | **Compatible, and the distinction matters.** The audit measured *content depth* (chars, panels, drill-downs); the research measured *capacity* (panels per viewport) and explicitly warns that a large backend does not establish browser capacity. Both hold: add content **and** keep the existing comfortable/promax/ultra names and the data-route ultra floor. No density-token rename. | Research §7; audit `spec/SCORECARD.md`, F-41 |
| X8 | **Research "0 signed-in competitor sessions… no human usability trials"** vs any temptation to claim parity. | **No parity claim is made anywhere in this backlog.** Where a package selects a pattern, it is a *pattern* selected from cited evidence, and the package says which part of it this platform can actually feed (F-36/MC-12: 472 of 1 100 API paths have no caller, so several panels have data already and several do not). | Research §2; `api-uncalled.json` |
| X9 | **WP-05's remedy vs `tests/integration/test_auth_flow.py::TestTokenRefresh::test_refresh_token_cannot_be_reused`**, which asserted that a rotated refresh token is refused unconditionally. | **Both are kept, with the contract made explicit — this is a deliberate change to auth behaviour, not a test bent to fit.** Rotation still refuses a consumed token *outside* the grace window and *without* the rotation's own cookie. Measured at `dc2efab` with the remedy in place, the test as written returned **200**: the first rotation had also set `hopefx_refresh_token` on the same client and the router's healing retry used it. The test now pins the strict contract with `REFRESH_ROTATION_GRACE_SECONDS=0` **and** an empty cookie jar, and two new tests assert the window's other half — the same pair inside it, a 401 after 50 ms. Documented in `.env.example` and `docs/API_REFERENCE.md`; the switch is read per call, so an operator can turn the window off without a reload. | `auth/service.py::_rotation_grace_seconds`, the retry branch in `auth/router.py`, `tests/integration/test_auth_flow.py` (45 tests), `/tmp/wp05_live.py` sections 1–5 |
| X10 | **`frontend/src/test/auth_flow_controls_have_names.test.tsx` was red at `dc2efab`** — WP-03 changed the profile payload and this neighbour kept the old fixture — while the package's own row claimed its gates were green. | **A gate-coverage gap, recorded rather than quietly fixed.** `frontend/package.json` has `vitest run` (231 files), but no ratchet or gate in `scripts/` runs the frontend unit suite, so a landed package can leave a file red and no gate notices. The fixture is repaired in `8d73170` (canonical `PublicProfile`) and the file is green. **A second file was red for the same reason:** `ai_chat_attaches_images_and_names_its_model.test.tsx` asserted the pre-WP-01 call shape (`toHaveBeenCalledWith(…, undefined)`) while `aiAssistantApi.send` now hands the non-streaming branch a live `AbortSignal` — repaired with `expect.any(AbortSignal)` in the WP-06 commit. Two landed packages, two neighbours left red, and no gate noticed either: the missing suite gate is WP-09's to add. | `npx vitest run src/test/auth_flow_controls_have_names.test.tsx` at `dc2efab` → **1 failed / 2 passed**; after the repair → **3/3**; `ls frontend/src/test/*.test.*` → 231 files |
| X11 | **X2/F-43 recorded the composition of `#e8e6e1` as "a labelled hypothesis (a `filter`/blend on an ancestor)".** | **Resolved: it is neither a filter nor a blend — it is the configured palette.** `frontend/tailwind.config.ts:25-49` re-aims `slate`/`gray`/`zinc`/`neutral`/`stone` at literal hexes ("Obsidian & Gold stock-palette remap"), and `slate.100` is `#e8e6e1`. Every element whose class says `text-slate-100` therefore renders that exact grey in **both** themes: 1.12:1 on the light ground (`--bg: #f4f2ee`) and 15.28:1 on the dark one — which is why the defect stays invisible in the theme the audit captured. The same reading explains `text-slate-300` → `#b3b1ab` (measured 1.92:1) and `text-slate-200` → `#d5d3cd` (1.34:1), each matching the rendered hex exactly. | `tailwind.config.ts:26`; rendered fg hexes in `colour/contrast-rendered.json` and `colour/theme-legibility-before-light.json`; `frontend/src/test/page_titles_and_money_follow_the_theme.test.tsx` asserts the literal-against-token ratio so the reading cannot drift silently |
| X12 | **The WP-07 patch vs the eight test failures its own regression run showed** — the run reports `8 failed, 2422 passed` and it is not obvious whether the patch caused any of them. | **None are its doing; one of them is its proof.** Re-run like-for-like over the same selection: **unpatched tree → 9 failed** (the same eight, *plus* `test_position_projection_keeps_what_the_broker_recorded.py::test_the_brokers_fill_time_reaches_the_response`, which is exactly the test that must fail while the `timestamp` fallback is missing), **patched tree → the same 8, unchanged**. So the new test demonstrably bites in the full suite and not only in isolation, and the pre-existing eight are untouched. Five of them are the new **F-47** (`NameError` in `brokers/oanda_paper_clock.py:210`); three are order-dependent and recorded with F-47 rather than claimed as product defects. | `pytest tests/unit tests/integration -k "position or trading or projection or paper or account_isolation"` at `7b038c7` with and without the patch; see F-47 for the failing test names |
| X13 | **The step-2 measurement round's own instruments, and what verifying them turned up** — three separate near-misses where a probe would have reported a number that meant nothing. | **All three were caught because the probe prints what it landed on, not just how many rows it counted.** (a) The first record-link test in `drilldown-proof.mjs` accepted a prefix minus its trailing slash, so the sidebar's own `/orders` link counted as a row destination and the click-through landed on the list page — the heading read `Orders`, not an order. (b) `RECORD_PREFIXES` was first declared at module scope while `page.evaluate` serialises only the function body, so every route errored `RECORD_PREFIXES is not defined`; it failed loudly rather than reporting zero anchors, which is why the mutation to inline it is visible in the file's comment. (c) The same probe cannot see the alert list's rows at all: it inspects `tr, [role=row], li, article` containers and `/alerts` renders `<div>` cards, so `rows=0` there is the instrument, **not** an empty page — the document-level anchor count (1) and the click-through are the evidence for that surface. Also confirmed in this round: `browser/links.mjs` structurally cannot see a record link that crosses top-level sections (its `detail-child` rule needs the same first segment), so its `detail=0` on `/dashboard` is not evidence of anything. | `audit-2026-10/browser/drilldown-proof.mjs` (comments at each fix); `drilldown/wp07b-*.json`; the click-through headings in the probe output |
| X14 | **The WP-08 headline — "every endpoint the display plan cites resolves against the running app" — measured as "0 of 206" on the first attempt.** | **The instrument was wrong, and the artefact was spectacular enough to be worth recording in full.** The first pass walked `app.routes` filtering `isinstance(route, APIRoute)`. With this FastAPI, `include_router` records an opaque `_IncludedRouter` per call and nested routes carry only their own router's prefix, so that walk sees **1 043** `/api/*` paths — the `/api/v1/*` aliases, which happen to be re-registered flat — and **0 of the 149 distinct cited endpoints**. It therefore reported 149 "missing" paths and would have been written up as the plan citing endpoints the platform does not serve. `core.router_registry.iter_api_routes` sees **2 109**; the same walk had already silently produced zero `/api/v1/*` routes inside production code (`router_registry.py:1005-1018` says so). Correct re-measurement: **206 of 206 citations resolve, 0 unresolved, 0 panels where not one citation resolves.** | `api/evidence.py::route_table` (uses `iter_api_routes`); `tests/unit/test_panel_evidence_contract.py::test_the_naive_route_walk_that_already_produced_a_false_finding_still_does`, which asserts the naive walk misses *every* cited endpoint, so the wrong instrument cannot come back quietly |
| X15 | **A route can resolve in the route table and still be unreachable over HTTP.** | **Measured, not theorised — this is the defect the acceptance test caught in its first run.** Registering the evidence router *after* `register_page_routes(app)` produced `404 {"detail": "No route for GET /api/evidence/panels"}` while `iter_api_routes(app.routes)` listed both routes as present. `register_page_routes` ends by adding a `/{full_path:path}` catch-all and a `StaticFiles` mount at `/`; Starlette matches in registration order, so the catch-all matched first and answered for the API path. The note at the bottom of `core/page_routes.py` already records the same trap for the GodMode mount ("putting it here left it unreachable") — this is its second occurrence. The router now registers with the others inside `core/router_registry.register_routers`, which also places it **above the `/api/v1/*` alias loop** — a second silent trap, since that loop walks the table once at the point it runs: `/api/v1/evidence/panels` was absent before the move and is present after. | The failing assertion first: `assert response.status_code == 401` → `404 != 401`. Now `tests/unit/test_panel_evidence_contract.py::test_the_evidence_routes_are_reachable_not_merely_registered` (an HTTP GET through the real app) and `::test_the_panel_routes_carry_their_v1_alias`. **The first version of that test was itself unreliable, and that is recorded here too:** it used `TestClient(app)` as a context manager, which runs the app lifespan and `StartupGateMiddleware`. Measured twice, it answered 401 in isolation (5 s) and **failed `404 != 401` after 129 s** in a combined run — the gate answers 503 for a claimed path until `app_state.initialized` is set, so a second `TestClient` in the same process sees a different world. It now goes through `httpx.ASGITransport` **without** the lifespan and with the gate disabled through its own documented switch, and it carries a control asserting the catch-all still answers an unmounted `/api/` path with its `No route for` 404 — so a 401 from somewhere else cannot pass as proof. The module runs in 5 s. |
| X16 | **WP-07 step 2's like-for-like regression evidence — "the same failure set with and without the patch, empty diff at 99 lines" — versus a test whose failure line is identical in both states for a different reason.** | **The diff had a blind spot, and it was hiding a defect this package introduced.** `tests/unit/test_api_endpoint_doc_is_generated.py` failed at HEAD *and* in the patched tree, so its two failure lines cancelled out of the diff — while the cause had changed: step 2's own `GET /api/trading/orders/{order_id}` is a documented endpoint, so `docs/API_ENDPOINTS.md` went stale and the generator's `--check` failed. Regenerating adds exactly **3 rows and removes 0** — step 2's route plus WP-08's two — and the module is green again (**9 passed**). A failure-set diff says which tests changed state, not why; the pairing needs the failure *message*. Recorded here rather than quietly repaired, because the method is used by every package in this backlog. **After the repair the same selection reports `0 failed / 1 035 passed / 3 skipped / 1 xfailed`** — one failure fewer than the 2 it started with at HEAD. | `/tmp/wp08_sel_mine.txt` vs `/tmp/wp08_sel_head.txt` (both contain the same two `FAILED` lines, from the stashed and unstashed runs over the same 39-file selection); `git diff` on `docs/API_ENDPOINTS.md` → `3 insertions(+)`; `pytest tests/unit/test_api_endpoint_doc_is_generated.py` → **9 passed** |
| X17 | **WP-09's check, once written — what verifying it turned up.** | **Five things, four of them mine.** (a) My first rule produced a **false positive**: it compared `frontend/production-artifact.json`'s `build_command` (`npm run build`) against `frontend/package.json`'s script body (`tsc --noEmit && vite build`). The manifest declares the entry point a deployer runs, not its expansion. The rule now requires an `npm run <script>` form, that the script exists, and that it invokes `vite build` — manufacturing a finding is as damaging as missing one. (b) **A third control pinned the wrong path, which F-32 had not identified:** `tests/unit/test_frontend_canonical_artifact.py::test_contract_selects_frontend_and_root_as_the_only_production_surface` asserted the whole canonical dict including `"build_output": "frontend/dist/"`. So the defect was enforced by the deployment guard in two places *and* by a unit test. (c) **One of my own new assertions was a source-text check** — `assert "/frontend/dist" not in source` — and it failed while the string legitimately remained in the module's explanatory comments. It was replaced with a behavioural one: restore the F-32 declarations in a fixture and require the guard to report at least three errors (the pre-fix guard reported PASS on exactly that input). (d) **One of my new expectations was wrong:** moving the Vite `outDir` does *not* implicate `app.py`'s constant, because that publishes the path the server *serves*, not where the build *writes*. The test now asserts the correct structure — the divergence is reported once, by the build-versus-mount rule, rather than repeated for every declaration. (e) The Dockerfile fix required resolving `outDir` against **each stage's own** `WORKDIR`: `WORKDIR /frontend` + `'../static'` produces `/static`, while the root Dockerfile's `WORKDIR /build/frontend` produces `/build/static` for the *same* repo-relative directory. A checker that hard-coded either absolute path would be wrong for the other file. | The five injections in `tests/unit/test_one_declaration_of_the_frontend_artifact.py`; the two that separate a derived check from two constants compared to each other (`test_moving_the_vite_out_dir_moves_what_is_expected`, `test_moving_the_mounted_directory_moves_what_is_expected`); `git diff` on the guard, which no longer contains either literal |
| X18 | **One of WP-12's own response fields was labelled by reading back the value the same code had just written.** | **Caught by the suite written alongside it, not by review.** The row projection did `entry.setdefault("event_id", _incident_id(entry))` and then `entry["id_origin"] = _id_origin(entry)`. `_id_origin` asks whether the entry has a stored id — and the line above had just supplied one, so an id the code *derived from content* was labelled **`stored`**. The `setdefault` also mutated the mapping it was handed. The fix is not to reorder the two lines (the mutation would remain) but to build a projection: `{**entry, "event_id": ..., "id_origin": ...}`. This is the audit's own "a value must not be measured by the instrument that wrote it" rule, one layer down in the code being audited. | `test_an_entry_with_no_stored_id_still_gets_a_stable_one` — failed `assert 'stored' == 'derived_from_content'` against the first draft |
| X19 | **A router included after `register_page_routes(app)` is unreachable, and the 404 says the route does not exist.** | **Hit while landing WP-12.** The two new routes were included at the *bottom* of `app.py`, after the SPA catch-all. They resolved in the route table (`iter_api_routes` listed `/api/superadmin/alerting/fired/{}`) and a live `GET` answered the catch-all's own `404 {"error": "no_route"}` — resolution is not reachability, again. The catch-all is mounted last **deliberately** (`core/page_routes.py` documents that anything after it is shadowed, and the GodMode mount was moved above it for the same reason), so the invariant holds and the trap is the failure mode: an author who appends a router gets a 404 whose message asserts the route was never defined. Moved above `register_page_routes(app)`, and the reachability assertion is `401` (the auth dependency) rather than `404`. **Not repaired as a defect** — the ordering is intentional and documented at the mount site; what was missing was a test that notices. | `iter_api_routes` listing the path while the live server answered `404 no_route`; `curl` → `401` after the move (`test_panel_evidence_contract.py` makes the same assertion for WP-08's routes) |
| X20 | **The regression selection has a denominator, and one red file sits outside it.** | `tests/integration/test_auth_flow.py` reports **9 failed / 36 passed** — identically at `HEAD` and with this session's packages (`git stash push -u` → same 9, then restored and verified with `sha256sum -c`), and identically alone or inside a batch, so it is neither order-dependent nor caused by these changes. The failures are **503** (`assert 503 == 200` at `test_auth_flow.py:597`, logout): the file builds its own `TestClient` and the startup gate is still holding the route, with `auth.service` logging *"Redis unavailable — using in-memory fallback"* in the same run. It is **not** in the 39-file selection, so every "0 failed" statement in this backlog is a statement about that selection — which is why the selection is named and its contents listed rather than summarised as "the suite". | `pytest tests/integration/test_auth_flow.py` → 9 failed / 36 passed, at `HEAD` and with the working tree |
| X21 | **F-50's root remedy is only safe if every caller already handles `None`, so it was counted rather than assumed.** | Outside development the in-process substitute is now refused and `get_sync_redis()` returns `None`. `None` is already the documented contract (`"Falls back gracefully to None when Redis is unavailable"`) and 33 modules read through that factory, so the question that decides whether the remedy is safe is *how many call sites use the client without a guard*. Measured: **108 call sites, 108 guarded, 0 unguarded attribute uses** — and the first pass's single reported violation (`api/superadmin/system_health.py:545`) was the instrument's fault: the guard is one line outside the `try` block my block-scoped scan stopped at, and that site answers **503** *"key … was NOT revoked"*. A scan is not proof, and this one is regex-based; what it establishes is that `None` is the contract in force. | The census script (2 passes — a 6-line window, then enclosing-block scope — the second correcting the first); `pytest tests/unit/test_an_unreachable_redis_is_not_replaced_outside_development.py` → 16 passed, and **8 failed / 8 passed** with the refusal removed from `cache/redis_client.py`, restored and verified by `sha256sum -c` |
| X22 | **The only test of a security control asserted the opposite of what the control does — and it was red, not hidden.** | `tests/unit/test_token_revocation_survives_redis.py` reported **5 failed / 1 passed**, identically at `HEAD` and with this session's packages (verified: same failure set, `diff` empty). Reading the cause rather than filing it as "pre-existing red": the implementation had **changed posture on its own**. `_TokenBlacklist.revoke` and `.is_revoked` now raise `TokenRevocationUnavailable` (wired to **503** in `api/auth.py` and `auth/router.py`) instead of falling through to a per-process set — i.e. the fail-closed answer the old file's own docstring said was "an owner decision, filed rather than taken". The tests still asserted fail-**open**, which is why they were red, and `docs/ai/MASTER_OUTSTANDING.md` §2 still said *"Neither behaviour is changed"*. So the repository's only test of token revocation said a revoked token reads as valid when Redis breaks — the opposite of the shipped behaviour. Rewritten to the fail-closed contract (a **strengthening**: refuse, do not accept) and re-verified by reverting the implementation to fail-open in a disposable copy → **7 failed / 2 passed**, restored by `sha256sum -c` → **9 passed**; the two that pass in both states are the healthy-path controls. | `pytest tests/unit/test_token_revocation_survives_redis.py` → 5 failed / 1 passed at `HEAD` (unchanged by my packages); the fixture's `_RedisThatBreaksAfterWorking` raising after working is what makes the degraded path reachable at all; injected revert of both raise-branches in `auth/service.py` |
| X23 | **A design artefact carries the same defect classes as production code, and only traversal finds them.** | **Six defects in a page whose only job is to be looked at.** (a) The row and the *Open record* button inside it both carried the incident id, so one click ran two handlers — invisible to reading, obvious to a click count (`render()` wrapped, `renders=2`). (b) The decision payload's `scenes_traversed` was a hard-coded list of all ten scenes: it reported complete coverage of a review that had opened none of them, which is the audit's "a value must not be measured by the instrument that wrote it" rule in its own artefact. (c) The clipboard fallback appended the JSON payload to the reviewer's notes textarea — a machine payload overwriting a human judgement, in the one field whose whole value is that a person wrote it. (d) Five columns at 375 px gave every cell ~26 px and h-scrolled the frame by 21 px. (e) The frame labelled **1440** rendered **1580** (or 1260 with the review layer open) because there was no desktop `max-width` rule, so a reviewer judging "desktop 1440" was looking at a size the platform never uses. (f) The fixed **Review layer** opener was parked at `right:352px` — x 1445–1568 — while the identity chip of the topbar sat at x 1526–1665: the review chrome covered the product chrome it exists to leave alone, and the same rule floated the opener over the frame in every state. It is now gated on the collapsed state, with the close control in the panel header and focus following the panel. Each fix is now a named check in `prototype-traverse.mjs` (**28 checks**), and the checks are proven fail-able by re-injecting all seven defects into a disposable copy: **FAIL, exit 1**, nine failure lines. | `renders=2` on the row button; `opened=10 not_opened=0` against 3 scenes actually opened; `stage=1580` claimed as 1440; `H-SCROLLS by 21px -> BUTTON.linklike small mono`; `display=block over_frame=true` for a control that should not exist in that state; injected copy → 9 failure lines |
| X24 | **Three of my own test assertions were wrong before the code was — twice for test-harness reasons, once for a claim I had not thought through.** | All three were found by running the new media-depth suite, not by reading it. (a) `performance.now` was mocked with `mockReturnValueOnce(1000).mockReturnValue(1042)`; React and the test library call it too, so the "once" was spent before the component rendered, both readings came from the same instant, and the panel printed `0 ms` for a real measurement — the *test* was measuring nothing. Fixed by mocking an implementation over a mutable clock no other caller can spend. (b) The transport test assumed jsdom flips `paused` when `play()` is called; it does not, so the test was asserting jsdom's fidelity instead of the control's behaviour. Fixed by supplying the element state the control actually reads. (c) The provenance test asserted the signed query never appears in `innerHTML` — but the `<video src>` attribute must carry it or the browser cannot fetch the media. The property that is true, and worth guarding, is narrower and more useful: nothing the panel **displays** contains it. A test that fails on the element doing its job teaches nothing; a test that passes on a leak teaches less. | `expected '0 ms' to be '42 ms'`; `pause()` never called because jsdom's `paused` never flips; `innerHTML` containing the very `src` attribute the media element requires |

---

## 2. Preservation inventory (what these packages must not break)

Verified against the pinned commit; every package below names the ones it touches.

| Preserved | Where it lives | Why it is listed |
|---|---|---|
| Paper/live mode separation, `BROKER_TYPE=paper`, `ENGINE_AUTOSTART=false`, live gating | `risk/manager.py`, `invariants/`, `core/health.py` | No package here enables, arms or routes a live order; the only trading-adjacent packages are read-only projections |
| Kill switch (POST-only, no GET) | `api/` (`/api/kill-switch/*`) | Not touched; no package adds a GET, and none arms it |
| Prop-firm rules loaded from `prop_firm_mode.json` | `prop_firm_mode.json` | Not touched |
| AI assistant authority (look up, never act; 5 read-only tools) | `ai/assistant/`, `ai/agent/loop.py` | New panels must not become tools; X6's rule keeps them as views |
| Auth/session semantics (httpOnly cookies, CSRF exemptions, rotation) | `auth/`, `hooks/useApi.ts`, `hooks/useWebSocket.ts` | WP-05 changes *when* a rotation is refused, never *whether* revocation happens |
| Public/community/education/support/billing/identity flows | `/`, `/pricing`, `/docs`, `/status`, `/community`, `/support`, `/wallet`, `/2fa-setup`… | Research §6 requires them preserved when moved into task navigation |
| Route inventory (97 routes) | `routes.tsv`, `App.tsx` | Nothing is removed or renamed; additions must not orphan a route |
| Colour ratchet (1 516, may only fall) and a11y debt list (64 files) | `scripts/frontend_colour_ratchet.py`, `frontend/a11y-debt.json` | WP-06 lowers numbers, never raises them; new tests must not add entries to the debt lists |

---

## 3. The backlog

Each package: **flow** (actor → goal) · **group** (one-group rule, `docs/ai/BACKLOG_GROUPS.md`) ·
**evidence** (finding IDs + research IDs) · **current code facts** · **change** · **acceptance test** ·
**status**.

---

### WP-01 — Make the documented frontend build pass, preserving chat context *and* cancellation

**Flow:** developer → ship a build · **Group:** 2 (how the platform is built) ·
**Evidence:** F-31 (confirmed), research §10A finding 1, research §9 order item 1 ·
**Approval:** none (build integrity; no visual change)

**Current code facts (read now).**
`hooks/useApi.ts:1802` — `send(message, sessionId?, images?, generationId?, signal?)` takes **five**
parameters, the fifth being `AbortSignal`. `:1810-1818` — `stream(...)` takes **seven**, the seventh being
`hubContext`, and `_streamChatRequest` (`:1711-1717`) sends it as `hub_context`.
`components/ai/AIChat.tsx:344-345` passes `hubContext` as the **fifth** argument of `send` in both
branches, so TypeScript rejects the file (`TS2345`) and `npm run build` fails (exit 2) — reproduced by
this audit and independently by the research packet. The same two lines also pass **no** `signal`, so the
non-streaming path has no cancellation at all.

**Change (additive, no behaviour lost).** `send` gains a sixth parameter `hubContext?: HubChatContext` and
forwards it into the request body exactly as `stream` does. `AIChat.tsx` passes
`controller.signal` (already constructed in that scope for the streaming branch) **and** `hubContext`, so
the non-stream path gains cancellation and keeps its context. No other caller of `send` changes: the
parameter is optional and appended last.

**Acceptance test.** `frontend/src/test/chat_send_carries_context_and_abort.test.ts` — asserts (a) the
non-stream call body contains `hub_context` when a context is supplied and omits it when not, (b) the
`signal` handed to axios is the caller's own `AbortSignal` (abort aborts the request), (c) the two
arguments are still independent — passing only the signal does not silently become context. **Negative
control:** the same assertions against the pre-fix signature fail with TS2345 at compile time, which is
the defect the package exists to catch. Build gate: `npm run build` (or `npx tsc --noEmit` plus
`npx vite build` on this checkout) must exit 0.

**Status: LANDED** — commit `b0345e7`; evidence row in §5.

---

### WP-02 — An unmeasured performance figure renders as absent, not as zero

**Flow:** trader → read portfolio performance and trust that a `0` means zero · **Group:** 0 (what the
operator sees) · **Evidence:** research §10A finding 3; `AGENTS.md` rule 2; audit F-41 (depth), and the
repo's own reference implementation ·
**Approval:** none — this is a truthfulness correction, and the pattern is already the repository's own
(`PositionDetail.tsx`, `lib/position_math.ts`)

**Current code facts.** `pages/Portfolio.tsx:181-191` derives twelve metrics with `?? 0` from
`selectPerformanceSummary`, and `:141-146` does the same for six account figures. The store is only
populated when a response containing a numeric `total_trades` arrives
(`hooks/useOrchestratorData.ts:249`), so `perf === null` means **no successful measurement**, and today
that renders as `+0.00%`, `0.00` and a green/red direction claim. `PositionDetail.tsx` states the
convention this violates.

**Change.** Replace the zero-defaults with an explicit tri-state: value present → render it; value
genuinely reported as zero → render `0`; value absent (no measurement, failed fetch, or field omitted) →
render `—` plus an accessible reason (`title` + `aria-label`, and a single visible line stating that
performance is unavailable rather than zero), with **no** positive/negative colour, because a direction is
also unmeasured. Same treatment for the account block's `balance`/`pnl` (the money figures), where the
fallback `equity = balance` is kept only when equity itself is absent.

**Acceptance test.** `frontend/src/test/portfolio_shows_absent_not_zero.test.tsx` — three states
(never-measured, measured-zero, measured-nonzero) asserted per metric; a stale-value case asserting the
last good value is not silently re-labelled as current without its age; and an assertion that an
unmeasured tile carries **no** directional colour. **Negative control:** inject `perf = null` and assert
`0` does **not** appear on any of the twelve tiles (this is the injection the research's fixture caught).

**Status: LANDED** — commit `ba3b0cf`; evidence row in §5.

---

### WP-03 — Trader profile: the real contract, and a follow that is a record rather than a counter

**Flow:** trader → view a profile, follow another trader, see who follows whom · **Group:** 0 ·
**Evidence:** F-42 (confirmed, three rendered proofs), F-44/X1, research C11 (durable entity routes,
object authorization) ·
**Approval:** none (defect repair; the existing page and route are preserved)

**Current code facts (verified).** Backend `api/profiles.py`: `_profile_to_response` returns
`social/profiles.py::TraderProfile.to_dict()` — `trader_id`, `username`, `created_at`,
`total_followers`, `total_following`. Frontend `pages/Profile.tsx` reads `profile.user_id` (`:127-128`,
`:245`), `profile.followers_count` / `following_count` (`:227-228`), `profile.joined_at` (`:229`),
`profile.display_name` (`:166`, `:212`), `profile.country` (`:205`, `:224`) — none of which the API sends.
Consequences measured live: the rendered page contains `/profile/undefined` (a link), counters rendering
`undefined`, and "Joined Invalid Date". `POST /api/profiles/{any}/follow` returns `200 {"followed": true}`
for a trader that does not exist and increments the *caller's* `total_following`; there is no follow
table, so `get_followers` returns `count` alongside an empty list.

**Change.**

> **Deviation from this plan, recorded rather than hidden.** The plan below said `country` should be
> *omitted* because "the platform does not store it". That was wrong: `users.country` is a real
> column (`database/user_models.py:109`) that no code read or wrote. Omitting a stored value would
> have been the defect, so the field is returned (the code, or `null` when unrecorded) and `PUT /me`
> writes it. An empty string is refused with 422 instead of stored. The same reading found the
> display name: `user_profiles.display_name` existed in the schema with no reader or writer, and the
> request model dropped the page's `display_name` field on the floor.

1. **Backend contract.** Add an explicit `PublicProfile` response built by one function, exposing the
   canonical names the store has (`trader_id`, `username`, `created_at`, `total_followers`,
   `total_following`) **plus** the two derived fields the UI legitimately needs and can have from data that
   exists (`joined_at` = `created_at`; `display_name` = `username` when no separate name is stored). Fields
   the platform does not store (`country`) are **omitted**, not defaulted — the frontend then renders
   nothing for them (X5's rule, applied to identity).
2. **Follow is a relation.** Add a `follows` table (follower_id, followee_id, created_at, unique pair) via
   the repository's existing SQLAlchemy/`SessionLocal` layer; `total_followers`/`total_following` become
   **derived counts over that table**, not free-running integers.
3. **Refusals.** Follow/unfollow return 404 for an unknown trader; follow is idempotent (a second follow
   does not double-count); unfollow without a follow is a no-op; self-follow stays a 400. `get_followers`
   / `get_following` return the actual relation rows (id + username), so a count always resolves to
   records.
4. **Frontend.** `Profile.tsx` reads the canonical names; the public-profile link uses `trader_id`. The
   page renders no field the server did not send.

**Acceptance test.** `tests/unit/test_profile_contract_and_follows.py` (backend) — contract fields present;
`country` absent rather than empty-string; follow on a missing trader is 404 **and changes no counter**;
double follow counts once; unfollow after unfollow does not go negative; the two counters equal the row
counts of the relation table in both directions; followers list carries usernames. Plus
`frontend/src/test/profile_reads_the_contract_it_is_sent.test.tsx` — with a **real-shaped** fixture
(canonical names only) the page renders a date, a real count, and a link containing the trader id, and
never renders the string `undefined`. **Negative control:** feeding the page today's payload makes both
frontend assertions fail (that is the defect).

**Status: LANDED** — commit `c29c5de`; evidence row in §5.

**What was added beyond the plan (all measured, all with tests).**
* `is_following` was resolved by a helper that called the auth gate with `credentials=None`, so a bearer
  header was ignored and a signed-in reader was told they follow nobody. Caught by the live check
  (`is_following: null` with a valid token), fixed, re-measured live: false → true → false across
  follow/unfollow, and `null` for an anonymous reader (which is an answer, not a zero).
* The page declared a Strategies card and a Recent Signals table it never fetched — both endpoints exist.
  They are fetched now, with per-section failure state; the signal table's units were wrong in both
  directions (confidence 70 → "7000%", P&L in dollars formatted as a percentage).
* The follow control swallowed every error (`catch { /* ignore */ }`) and moved the counter by ±1 locally;
  it now shows the failure and takes the count from the server's response.
* Avatar upload linked the file only in process memory, so a restart orphaned a durable image; the link is
  written to `user_profiles` too, and the response says where it landed.

---

### WP-04 — The public "track record" reports trades, and names its samples as samples

**Flow:** public visitor → read the performance surface and be told what the number is · **Group:** 2 ·
**Evidence:** F-45 (confirmed: public endpoint says 138 trades while the DB held 0, because
`total_trades=len(returns)` at `api/performance.py:406`), research §8 ("a calculation opens contributing
records and assumptions") ·
**Approval:** none (the endpoint stays public; its payload stops misnaming a unit)

**Current code facts.** `_compute_public_stats` (`api/performance.py:356-412`) sets
`total_trades=len(returns)` where `returns` are period-over-period equity changes, and derives `win_rate`
from the share of equity intervals that rose; the payload's `note` asserts "Live paper trading results".
The empty-curve branch (`:358-374`) already uses the honest `_db_trade_count()` — so the two branches
disagree about what the field means.

**Change.** `total_trades` reports the count of closed trades from the same store the rest of the module
reads (`_db_trade_count()` / engine fills), in both branches. The sample-derived figure is kept, renamed
(`equity_samples`), because it is genuinely useful and removing it would lose information. `win_rate` is
computed from closed trades; when there are none it is `null` (unmeasured) rather than `0.0`, with the note
saying so. `start_date` keeps the first *measurement* date and says which it is.

**Acceptance test.** `tests/unit/test_public_stats_count_trades_not_samples.py` — a fixture with 40 equity
samples and 3 closed trades asserts `total_trades == 3`, `equity_samples == 39` (samples − 1 intervals),
`win_rate` computed from the 3 trades; a second fixture with zero trades asserts `win_rate is None` and a
note that names the absence. **Negative control:** the pre-fix implementation returns 39/0.0 on the same
fixture — the assertion that fails on it is the one that counts.

**Status: LANDED** — commit `53bdd6d`; evidence row in §5.

**What the implementation added beyond this plan (all measured, all with tests).**

* **The second `PublicPerformance` builder disagreed with the first.** `GET /api/performance/account`
  counted only the *live broker session's* closed trades, while `/api/trading/trades` had already been
  fixed for "every restart wiped the visible history" by merging the session book with the DB ledger and
  de-duplicating. Measured live: with three closed trades in the ledger and none in the session, the trade
  list returned 3 rows and the account summary returned `total_trades: 0`. Both builders now count the same
  merged rows; the curve stays the broker's and the note says which is which.
* **The public payload's reader was claiming more than the payload did.** The landing-page bar rendered a
  green pulsing `Live data` badge unconditionally, over a row of em dashes, and its label `Total trades`
  now has to mean closed trades. It reads `Closed trades` + `Equity samples` as two columns and only claims
  live data when a measurement is behind it (`equity_samples > 0`); a partial/older payload fails closed to
  `Awaiting first sample`.
* **An unreadable store is published as absent, not zero.** `_db_closed_trade_pnls()` returns `None` when
  the read failed, `_db_trade_count()` inherits that, and both response builders publish `total_trades:
  null` with a note naming the failure. Live evidence: the first attempt at the workflow check inserted rows
  in a text format the `DATETIME` column cannot read back, and the endpoint answered
  `total_trades: null` + "The closed-trade store could not be read, so the record is not measured" instead
  of a fabricated 0 — the pre-fix code would have answered `0`, i.e. "no trades".
* **`max_drawdown_pct` is `null` when there is no curve to measure** (an empty curve published `0.0`, which
  reads as a measurement of a flat account).

**Correction to this plan's acceptance test.** The pre-existing
`tests/unit/test_public_performance_counts_closed_trades.py` measured the same property from the curve
(`_with_opening_balance()` makes N trades produce N returns) and kept asserting `total_trades == 1` for one
trade with no store injected. Its intent — the page's count must equal the trades the app records — is
preserved; its *fixtures* now inject the trade P&Ls (`closed_trade_pnls=`), because "one point per trade"
holds in one of `_load_equity_curve()`'s four branches and the flat-baseline branch published
`total_trades: 1, win_rate: 0.0` for an account that had never traded.

---

### WP-05 — A rotated refresh token is refused once, and that must not log the user out mid-page

**Flow:** signed-in operator → keep working while tokens rotate · **Group:** 2 ·
**Evidence:** F-46 (confirmed: server behaviour reproduced with curl — rotated token → 401; two
simultaneous refreshes → both 200; 14×200 then 1×401 in the backend log — plus two client refresh paths
that cannot see each other) · **Approval:** none (session robustness; no UI change)

**Current code facts.** `auth/router.py:857` resolves `body.refresh_token or cookie`, so a stale body token
beats a valid cookie. `auth/service.py:738-765` looks a session up by `token_hash AND is_revoked = False`,
revokes it on rotation, and returns "Invalid or expired refresh token" (→ 401) when the lookup misses.
`hooks/useApi.ts:220-330` dedupes refreshes behind a module-level `_refreshPromise`, but
`hooks/useWebSocket.ts:157` fires its **own** `fetch('/api/auth/refresh')` outside that promise; both
`setRefreshToken()` independently. `_isDefiniteAuthRejection` (`useApi.ts:230-236`) treats the 401 as a
definitive logout.

**Change.**
1. **Server, refuse-safe:** when the body token is rejected but the request carries a valid refresh
   cookie, the cookie is used (the reverse is not allowed) — a client that is out of sync with itself is
   healed instead of logged out. Revocation semantics do not change: a rejected token is still rejected,
   and this never resurrects a revoked session, it only stops one stale *presentation* from killing a valid
   one.
2. **Server, rotation grace:** rotation records which session it rotated *into*; a replay of a
   just-rotated token within a short window returns the **same** new pair (idempotent) instead of 401, so
   two racing callers cannot produce a divergence. Outside the window, behaviour is as today.
3. **Client, one refresher:** `useWebSocket.ts` uses the same single-flight refresher as `useApi.ts`
   (exported for this purpose) rather than its own fetch.

**Acceptance test.** `tests/unit/test_refresh_rotation_is_idempotent.py` — (a) two calls with the same
token inside the window both succeed and return the **same** access token; (b) the same replay outside the
window is 401; (c) a rejected body token with a valid cookie succeeds; (d) a revoked token is still
refused with no cookie (revocation is not weakened — this is the injection: delete the `is_revoked` filter
and this assertion must fail). Client side:
`frontend/src/test/only_one_refresh_per_page_load.test.tsx` — a fresh document with a mounted WebSocket
issues exactly **one** `POST /auth/refresh`.

**What was implemented (`8d73170`).**

1. **Server, refuse-safe (as specified).** The refresh route resolves the body token and the cookie
   separately; when the body token is refused and the two differ, it retries **once** with the cookie and
   logs the healed session. One direction only — a refused cookie never makes a body token acceptable.
2. **Server, rotation grace (as specified, with a switch).** Rotation records the pair it issued under the
   hash of the token it consumed; a replay inside the window returns the **same** pair. The window is
   `REFRESH_ROTATION_GRACE_SECONDS` — **read per call**, default 30 s, `0` restores strict single-use —
   and it is bounded: expired entries are evicted on write, the table is capped at 2 048 entries,
   `logout` pops the presented hash and purges the user, `logout_all` purges. A replayer therefore
   receives a pair that already exists; no new credential is minted for it.
3. **Client, one refresher (as specified).** `hooks/useWebSocket.ts` calls `authApi.restoreSession()`
   instead of its own `fetch('/api/auth/refresh')`, so the store is updated by the path that owns
   rotation.

**Evidence — and the two places the injected defect changed the work.**

- `tests/unit/test_refresh_rotation_is_idempotent.py` — **13/13**. The in-memory engine is
  `StaticPool` + `check_same_thread=False`; a plain `:memory:` engine hands the `asyncio.to_thread`
  worker its own empty schema and the test measures the fixture instead of the code.
- **Three injected defects, three distinct failure sets** (each restored and re-verified by
  `sha256sum -c`): remove `is_revoked=False` from the lookup → **10 failed / 3 passed** (all of
  `TestRevocationIsNotWeakened` among them); make the window never expire → **1 failed**
  (`test_a_replay_after_the_window_is_refused` — the bound this package added); make
  `_rotation_grace_purge` a no-op → **2 failed**. *The first draft of the suite passed with a dead purge*:
  `logout` was covered by its explicit hash pop and `logout_all` was tested on a token that had never
  rotated, so nothing exercised the purge. The two tests that now fail under Defect 3 were written
  because of that measurement.
- **Revert controls:** the whole `auth/service.py` back at `dc2efab` → 13 errors (the implementation is
  absent, which proves the tests bind to it, not that it is secure); the whole `auth/router.py` back at
  `dc2efab` → **1 failed** (the cookie-healing test).
- **Client control:** `frontend/src/test/only_one_refresh_per_page_load.test.tsx` — 3/3 with the fix,
  **3 failed** with the pre-fix hook, reporting `refresh requests on the transport(s): axios: 1, fetch: 1:
  expected 2 to be 1` and an auth frame carrying `tok-fe…` instead of `tok-new`. The test holds the axios
  refresh open so the socket handshake lands *while* the REST rotation is in flight — the only instant a
  second refresher does damage. (The first version of this test also gated nothing: by the time the
  mocked socket delivered `connected`, the rotation had settled and it passed pre-fix.)
- **Live workflow check** (`/tmp/wp05_live.py`, against the restarted dev stack on `:8000`): **13/13
  PASS** — two racing refreshes both 200 with the same pair and that access token works; the
  rotated-into token rotates again; a replay after 35 s is refused 401; a stale body token with a valid
  cookie is healed 200; logout is accepted and the token is then refused 401 (logout is CSRF-protected,
  so the probe authenticates with the bearer token — the middleware's documented exemption); a garbage
  token and no token are both 401.
- **Regression:** every `tests/unit/test_auth_*.py`, the new suite, the doc suites and
  `tests/integration/test_auth_flow.py` → **367 passed / 11 skipped**; the touched frontend suites →
  97 passed; `npx tsc --noEmit` clean; `npm run build` ok; `doc_metrics --check` → 13 documents / 39
  figures / **0 drifted**; the generated endpoint doc is unchanged (no route or schema change).
- **Collateral repair, X10:** `auth_flow_controls_have_names.test.tsx` was red at `dc2efab` (WP-03's
  payload change left the old fixture); repaired to the canonical `PublicProfile`, 3/3.

**Status: LANDED** — commit `8d73170`, pushed. The rotation-reuse contract change is stated in X9.

---

### WP-06 — The invisible-on-light text: fix the worst elements, then ratchet the mechanism

**Flow:** any user whose OS is in light mode → read the page title and the money figures · **Group:** 0 ·
**Evidence:** F-43 (confirmed on pixels: 1 016 elements below their floor, 113 under 2:1, 93 of 96 routes;
358 of the confirmed carry `text-slate-*`), F-38 (479 elements in the 3.5–4.5 band from theme tokens),
research §10A finding 2, X3 ·
**Approval:** **partly** — see the split below

**Current code facts.** Tailwind's fixed palette cannot follow `[data-theme]`, so
`text-slate-100/200/300` renders light-on-light in the light theme: `/dashboard` `h1.text-slate-100`
1.12:1, `/portfolio` `span.text-slate-100` (`$100,000.00`) 1.25:1. The repository's ratchet counts **hex
literals only** (`frontend_colour_ratchet.py:94`), so this mechanism is outside it. The theme blocks in
`index.css` already define the tokens that fix it.

**Measured before the change** (`audit-2026-10/browser/theme-legibility.mjs`, a probe added here that
renders the pages in both themes and computes the ratio *itself*, in Node, without importing the census
instrument's helper): 23 targeted elements on 6 operating routes — **17 below their floor in the light
theme** (worst 1.12:1) and **0 below in the dark theme**. The set is the page title on `/dashboard`,
`/portfolio`, `/pnl`, `/trade`, `/watchlist`, `/master-control`; the P&L figures on `/pnl`; and the
account money strip on `/trade`. Stored as `colour/theme-legibility-before-{light,dark}.json`.

**(a) Implemented — defect repair, no approval needed.** 13 call sites in 8 files, classified one at a
time: the page title (`components/PageHeader.tsx`, which is the title on every page that uses it), the
`Super Admin` h1 and its panel title, the dialog title (`components/Modal.tsx`), a card heading
(`pages/Wallet.tsx`), the KPI value (`components/MetricCard.tsx`), the P&L stat value
(`pages/PnLDashboard.tsx`), the mid price plus the Balance/Equity/Free-Margin strip (`pages/Trade.tsx`),
and the symbol and mid-price columns (`pages/Watchlist.tsx`). Each moves from the fixed palette to
`text-strong` (`--text-strong`); size, weight and layout are untouched. Measured after: **5 below floor in
the light theme**, all five the `text-[var(--bull)]` gain figures at 3.69:1 (the F-38 near-miss band), and
all 23 still passing in the dark theme (worst unchanged at 5.19:1; the titles brightened 15.28 → 17.92:1).
Stored as `colour/theme-legibility-after-{light,dark}.json`.

**(b) Implemented — a ratchet for the second mechanism.** `scripts/frontend_light_palette_ratchet.py`
counts `text-{slate,gray,zinc,neutral,stone}-{50,100,200,300}` under `frontend/src/` (`.tsx`, `.ts`,
`.css`; test files excluded, because a test that asserts which class an element carries has to name it).
Baseline `docs/FRONTEND_LIGHT_PALETTE_DEBT.json` = **137 uses in 33 files** (151 before this package's 13
substitutions). The number may only fall; a file that reaches zero is deleted from the baseline. Control:
injecting one `text-slate-100` back into `PageHeader.tsx` makes `--check` exit 1 with `RISE
frontend/src/components/PageHeader.tsx: 1 -> 2`; restoring the file returns it to exit 0. The existing hex
ratchet was re-run and its baseline banked (1515 literals in 169 files).

**(c) Still needs design approval — and now has its measured inputs.** Two decisions this package may not
take: (i) the **remaining fixed-palette text uses** in the shipping tree — table cells, form controls and
tab states, where `tabular-nums text-slate-200` money cells measure 1.34:1 and `text-slate-300` 1.92:1 in
the light theme; and (ii) the **F-38 band** — the `text-[var(--bull)]` figures at 3.69:1 on the light
ground, where the token is already theme-aware (`--bull: #0b8f5a` in light) and the elements are 18px bold,
just under WCAG's 18.66px large-text threshold, so the remedy is a token value or a size, not a class. A
prototype/approval surface (the `flow-prototype` skill) covering the light-theme identity is the gate for
both.

**Acceptance tests, as run.** `frontend/src/test/page_titles_and_money_follow_the_theme.test.tsx` — 8
tests: the token arithmetic in both themes (computed in the test from `index.css`, floor 4.5:1), the
palette literal being replaced (slate.100 on the light ground < 2:1, read from `tailwind.config.ts`), and
the rendered DOM of the three shared components. **Negative control:** those three components reverted to
`dc2efab` → the 3 DOM tests fail while the 5 arithmetic tests still pass (correctly — the tokens were
always legible; the elements were not using them), then restored and green. Whole-suite gate: `npx vitest
run` → **232 files / 3 304 tests passed**; `npx tsc --noEmit` clean; `npm run build` ok;
`doc_metrics.py --check` 0 drifted; both colour ratchets at or below baseline.

**Status: (a) and (b) LANDED** — commit `00132e1`. **(c) NEEDS-DESIGN-APPROVAL**, with its inputs
measured and listed above.

---

### WP-07 — Record-level drill-down: prove the one that exists, add the ones that do not

**Flow:** trader → click a row and inspect the record it stands for · **Group:** 0 ·
**Evidence:** F-44 **as revised by X1/MC-13**, F-40 (0 of 82 components expose column configuration; 2 of
82 link to a detail route), research C08 (blotter + event history), C11 (evidence inspector with a durable
route and return state), §6 (order → risk decision → fills/fees → position/P&L), §8 ·
**Approval:** **yes for the new inspector surfaces** (they are new interaction containers); the two
sub-steps below are the pre-approval evidence

**Current code facts (re-checked against the code, 2026-10-13).** Only `/positions/:id` and `/profile/:id`
are parameterised (2 of 97). The position page is fully built (`PositionDetail.tsx`, with its own
reachability test). The earlier reading here — *"linked from `PositionsTable.tsx:458` and
`Dashboard.tsx:353`"* — was a **markup** reading, and half of it was wrong at runtime: `/portfolio` did
carry a real `a[href]` ("Inspect", `PositionsTable.tsx`), while the dashboard row (`Dashboard.tsx`) carried
`role="link"` + `onClick` and **no anchor at all**, so it was clickable, keyboard-operable and invisible to
every link inventory. Orders, trades, signals and instruments have **no** detail route; the blotter has no
column configuration, no saved views and no filter groups anywhere in the product (F-40).

**Change, in dependency order.**
1. **(no approval) Prove the path that exists:** seed a synthetic paper position in the **dev** database
   (labelled a fixture, never a real account), then re-run `browser/links.mjs` on `/dashboard` and
   `/orders` and capture the rendered row link and the detail page. This turns "the markup has it" into
   "a user reaches it", and it is the evidence the inspector packages need.
2. **(no approval) Detail routes for the other records:** `/orders/:id`, `/trades/:id`, `/signals/:id`
   following the `PositionDetail.tsx` pattern (tokens only, absent-not-zero, read-only), each fed by the
   endpoints that already exist (`/api/trading/orders/{order_id}`, `/api/journal/trades/{trade_id}`,
   `/api/signals/{alert_id}`-family, `/api/orders/advanced/{order_id}`) — MC-12's uncalled inventory is
   the source, so no new backend surface is invented.
3. **(needs approval) The evidence inspector container** — drawer vs route, return-state,
   focus restoration, and the metric → contributions → ledger chain of research §6/§8 — goes to a
   `flow-prototype` review surface first, together with the column-configuration/saved-view work (C05).

**Acceptance test.** Step 1's artefact (`links/links.json` re-run + two screenshots) plus
`tests/integration/test_record_routes_resolve.py` (each new parameterised route returns its record and 404s
for an unknown id). Step 3's acceptance is the approval record itself, not a test.

**Status:** step 1 `LANDED` (commit `2deb12e`; evidence in `drilldown/`) · step 2 `LANDED`
(commit `8bf3d85`) — all three record routes now work, the one that was blocked on F-49 having been
unblocked on 2026-10-13 (see §5, *F-49*) · step 3 **review surface built and traversed 2026-10-13 ·
awaits your verdict** — nothing in `frontend/src/` changes until then.

**Step 3 — the review surface, and what traversing it found.** `docs/audit/prototypes/WP-07-step3-inspector/`
(`evidence-inspector.html` + `README.md` with the compact brief, the state and transition map, the
container decision record and the N/A states): one self-contained file, **18 scenes**, fixtures shaped
from the endpoints' own field names. The container clause under review is **route as the durable home,
inline for the hops, a popover for provenance, a drawer for a peek from a workspace plane** — with the
route and the drawer rendering the *same* content component, which the harness checks by comparing the
figure sets for one record. `audit-2026-10/browser/wp07-traverse.mjs`: **82 named checks, PASS exit 0**
(18/18 scenes; the rail's six hops; every figure sourced; the costs total from *measured rows only*;
absent values as dashes; the N/A hops named with reasons; the 404 and the 503 kept distinct; the return
trip focusing the row's own link; reduced motion ≤1 ms with content intact; 28/40/52 px; no horizontal
scroll at 375; the export 12/18 fresh vs 18/18 full). `wp07-inject-ui-defects.py`: **21 defects injected
one at a time, 21 caught, `bad: 0`**. Evidence: `audit-2026-10/design/wp07-prototype-traverse.json`,
`…-injected.json` and three frames; both commands are in `bootstrap.sh`.

**Traversal found four defects in the surface and two in its own harness** — the hop reset on every
render; the drawer re-opened itself on the next paint so Escape could never close it; the source chip
reported `aria-expanded="false"` while its popover was open (an object compared to a string); and the
blotter rendered hard-coded headers while the scene claimed they came from the stored view, so the claim
is now a property of the code (one `SAVED_VIEW.columns`, one cell renderer, two readers) rather than a
caption. Both harness gaps were mutants that changed nothing: a `source:null` shadowed by a later key in
the same object literal, and an anchor in code that no longer ran.

**F-77, exposed by the chain itself, was fixed the same day.**
The pre-trade gate's decision was **not retrievable for the order it permitted or refused** — the gates
ran inline in `POST /api/trading/orders`, a pass wrote `logger.debug`, a breach answered 403 in that one
response, `_log_compliance()` recorded the trade rather than the permission, and nothing answered "why was
this order allowed". **Landed:** `persistence/risk_decision_store.py` (append-only decisions, insert-once
link to the permitted order, `:memory:` refused) plus every gate recording its own decision inside
`api/trading.py`; a permit is written **before** the broker is asked and an unrecordable permit stops the
order (503); a refusal is recorded too and its id travels on the 403's `X-Risk-Decision` header, because a
refused order has no order id. Reads: `GET /api/trading/orders/{order_id}/risk-decision` (the decision /
`recorded: false` with a reason that is explicitly not a claim nothing was checked / **503** when the
ledger cannot be read, never 404) and `GET /api/trading/risk-decisions/{decision_id}` (scoped to its
owner). Controls **29**, **15 injected defects → 15 failures, `bad: 0`**
(`audit-2026-10/inject_f77_defects.py`, in a disposable worktree). The surface's `not recorded` hop is now
a migration state for orders placed before the ledger; the built inspector reads the real decision.

**Step 2 — landed, with what it measured.** Three record routes, each following `PositionDetail.tsx`
(tokens only, absent-not-zero, read-only), each fed by an endpoint verified to exist rather than a new surface
invented — except the one gap the backlog itself predicted:

| route | source | measured |
|---|---|---|
| `/orders/:id` | **added** `GET /api/trading/orders/{order_id}` | 2 rows → **2 record anchors**; click-through heading `EURUSD FILLED`, page reads `Filled of ordered 0.2 / 0.2 · Fully filled` |
| `/alerts/:id` | `GET /api/alerts/{alert_id}` (exists) | `/alerts` 1 record anchor; click-through heading `XAUUSD above 3400`, page reads `Times this alert has fired 0 · it has not fired yet` |
| `/journal/:id` | `GET /api/journal/trades/{trade_id}` (exists) | **UNBLOCKED 2026-10-13 (F-49).** The endpoint answered 500 for every stored row; it returns the row now, with the trade fields a note does not hold shown as absent rather than as zeros |

`/orders/{order_id}` had `DELETE` (cancel) and `PATCH` (modify) and **no GET** — an order could be cancelled
through a URL that could not be read. The new GET resolves through `_collect_orders`, the *same* function the
list endpoint now calls, so the two cannot drift into disagreeing about what an order is; and because that
collection is ownership-scoped by construction, another account's order is simply absent and answers 404.

Two fields the order projection was dropping, found by building the page that needed them: `filled_quantity`
and `stop_price` are both on the broker's `Order` (`brokers/base.py:185-196`) and neither reached the client —
so an order that filled 0.05 of 1.00 looked identical to one that filled completely, and an order carrying a
stop looked like one without. Both are now on the row (a ledger row reports its filled quantity as its
quantity, and `null` for the stop it does not record — never `0.0`, which would read as a stop at zero).

**Acceptance test:** `tests/integration/test_record_routes_resolve.py` — **6 passed, 1 xfailed**. It asks every
record route two questions, because a route that only ever 404s would pass a "refuses unknown ids" test and
still leave the drill-down broken: does the owner get the record, and does anyone else get 404 (not 403 — a 403
would confirm the id is real). Anonymous readers are refused at 401 on all three before any record logic runs.

**Reported, not patched, from this round:** **F-48** (any authenticated user can read and delete another user's
`/api/signals/alerts` records — reproduced with two synthetic accounts) is why `/alerts/:id` reads the
ownership-checked `/api/alerts` family and why a test asserts the page never calls the unscoped one. **F-49**
(the journal's table and response model disagree; its write path needs a ledger row that paper fills never
create) is why `/journal/:id` is blocked.

**Step 1 — landed, with what it measured.** Two labelled paper positions were created through
`POST /api/trading/orders` (never seeded rows), and the surface was measured twice:

| route | rows | clickable with no anchor | real links to a record route |
|---|---|---|---|
| `/dashboard` before | 2 | **2** | **0** |
| `/dashboard` after | 2 | 0 | **2** ("Inspect" per row) |
| `/portfolio` (unchanged) | 2 | 0 | 2 |
| `/orders` (unchanged) | 2 | 0 | 0 — still no drill-down; that is step 2 |

The click-through reaches `/positions/fae7c60d-…`: heading `EURUSD`, `empty_state=false`, and the page
reads `… SHORT · opened 11m ago …`. **Producing that evidence exposed two defects, both fixed here:**

1. **Dropped, not absent.** `brokers/paper_trading.py:2061` records the fill time as `Position.timestamp`
   (`brokers/base.py`), and `api/trading.py` projected only `opened_at`/`created_at` — so the API shipped
   `"opened_at": ""` for a live paper position and the dashboard rendered `Invalid Date` per row while the
   detail page rendered `Opened —`. The projection now falls back to `timestamp`, and a test that supplies
   the broker's real attribute set (no `opened_at`, no `created_at`) fails on the pre-fix code with exactly
   the observed `''`.
2. **An unmeasured value rendered as a value.** `fmtRelative` guarded `null` only, so `''` produced
   `"opened NaNd ago"`; `Dashboard.tsx:380` called `new Date(p.opened_at).toLocaleString()` directly
   instead of the shared `fmtDateTime`. Both now read an unparseable timestamp as absent (`—`). This is the
   "unmeasured is absent, never zero" rule applied to a date.

**Note on the instrument, recorded so it is not mistaken for a result:** `browser/links.mjs` classifies a
*record* link as `detail-child` only when it has more segments **and** the same first segment as the page
it sits on, so a `/dashboard → /positions/<id>` link is structurally invisible to it. `links.mjs` therefore
reports `detail=0` on `/dashboard` both before and after the fix, while the row-level probe counts two real
anchors on the same page. The row probe (`browser/drilldown-proof.mjs`) is the measurement of record here;
`links.json` is kept as the second opinion it is. Its `/positions` row is also not a page — there is no
bare `/positions` route, so that line measured the sign-in fallback.

---

### WP-08 — Panels carry their own provenance, so an inspector (or the assistant) can cite a source

**Flow:** operator or AI → ask "where did this number come from" and get an answerable reference ·
**Group:** 0 · **Evidence:** research C12 (AI-readable widget metadata), C11, §8 (the full panel
contract), this audit's F-37 (capability presented as prose instead of displays), F-36/MC-12 (472
endpoints with no caller), `spec/DISPLAY-PLAN.md` (64 panels, each already naming its endpoints) ·
**Approval:** none for the backend contract (it renders nothing); approval required before any *display*
of it

**Current code facts.** `frontend/src/hub/panelSchema.ts` already declares panel descriptors with
accessible label/role, fields, renderability and empty/missing-data behaviour; `scripts/ai_platform_catalogue.py`
already derives a page catalogue from `navConfig` and is checked in CI. There is no server-side statement
of where a panel's numbers come from.

**Change.** A read-only `GET /api/evidence/panels/{panel_id}` returning the contract research §8 asks for —
panel id and type, purpose, context axes (account/instrument/strategy/time), permission required, source
dataset and endpoint(s), source and received timestamps, freshness state
(`live`/`paper`/`delayed`/`stale`/`unavailable`), calculation or model version, and related entity ids —
built from a registry that maps panel ids to the endpoints the panel reads, **validated at import time
against the running app's own route table** so a panel cannot name an endpoint that does not exist (the
same discipline `spec/DISPLAY-PLAN.md` uses). Unknown panel id → 404 with the list of known ids. It reads
nothing user-specific without the caller's own auth, and it never returns another user's data.

**Acceptance test.** `tests/unit/test_panel_evidence_contract.py` — every panel id in the registry resolves
to at least one real route in `app.routes`; a panel whose endpoint is removed fails the test (injection:
delete one mapping target and the test must fail); unknown id → 404 naming the alternatives; freshness is
`unavailable` rather than `live` when the underlying probe cannot answer (rule 2 applied to provenance).

**Status: LANDED (backend contract only — no display; displaying it still needs the `flow-prototype`
approval this package always required).** Implemented as `api/evidence.py` + the generated
`api/panel_registry.json` (64 panels, 206 citations, derived by `scripts/build_panel_registry.py` from
`spec/DISPLAY-PLAN.md`), registered in `core/router_registry.py` with the other routers, and validated at
app assembly against the complete route table — assembly **refuses** to start on an unresolvable citation.
Freshness reads the platform's one existing authority (`data_layer.orchestrator.get_feed_outage_status()`
→ `health`, plus the price engine's own `price_source`) rather than inventing a second one; a probe that
cannot answer is `unavailable`, never `live`. What the plan does not state — permission, source dataset,
model version, related entity ids — is returned as `null`/`[]` **and named in `unstated`**, so a caller can
tell "not declared" from "declared and empty". See X14 for the instrument error this measurement began
with, X15 for the route that resolved but was not reachable, and X16 for the stale generated doc it also
repaired.

---

### WP-09 — One declaration of the frontend artifact

**Flow:** deployer → build and ship the SPA the application actually serves · **Group:** 2 ·
**Evidence:** F-32 (five declarations disagree; a deployment copies a directory the build never creates) ·
**Approval:** none

**Current code facts.** The application serves the built SPA from `static/` (this audit built
`frontend` → `static/` and served it end-to-end on :8000); the documented command `npm run build` fails
(WP-01) while `npx vite build` succeeds. Several documents and a Dockerfile still describe a different
output directory.

**Change.** After WP-01 lands, align the declarations to the one directory the server mounts, and make the
build command the documented one. Any script that copies a non-existent path is corrected to the real one.

**Acceptance test.** A check that the path named in each declaration equals the path `vite.config.ts`
emits and the path `app.py` mounts — `scripts/ci/gate_*` style, so drift fails CI rather than review.

**Status: LANDED.** `scripts/frontend_artifact.py` derives the answer from the two files that decide it
(`frontend/vite.config.ts`'s `outDir` resolved against the config's own directory, and the directory
`core/page_routes.py` mounts) and compares every declaration against that pair: the manifest, `app.py`'s
`CANONICAL_FRONTEND_ARTIFACT`, and the `COPY --from=frontend-builder` line in **both** Dockerfiles,
resolved against each stage's own `WORKDIR`. The three false declarations now say `static/`;
`deployments/docker/Dockerfile` copies `/static`, which is what `WORKDIR /frontend` + `outDir:
'../static'` produces. `scripts/ci/gate_frontend_artifact.py` is the gate.

**The guard was replaced rather than repaired.** `deployments/verify_frontend_surfaces.py` — and, as it
turned out, `tests/unit/test_frontend_canonical_artifact.py` — asserted the literal
`CANONICAL_FRONTEND_ARTIFACT = "frontend/dist"` as the contract, so they could not detect the defect they
existed for: **a control that cannot fail is not a control.** The test that pinned the string now compares
against the derived value. See F-32 for the re-measurement and X17 for what verifying the check itself
turned up.

---

### WP-10 — Selection, filtering and saved views on the tables that hold records — FIXED 2026-10-15

**Flow:** operator → filter a blotter, save the view, come back to it · **Group:** 0 ·
**Evidence:** F-40 (0 of 82 components: column configuration, saved views, filter groups), F-44/X1
(drill-down exists in two components only), research C05 (column templates, filter groups and saved views
— with the caveat that filtering must be server-scoped and totals must use the same scope) ·
**Approval:** **yes** — new interaction container and a new persistence contract

**Current code facts.** `/orders` in the capture declares 4 tabs but renders 0 tables (empty account);
`components/DataTable.tsx` serves three pages; the platform mostly builds rows from `<div>`/`<li>` (MC-6).

**Change (to be prototyped first):** a saved-view store scoped to the user (server-side, since a filter
that only exists in the browser cannot be shared or deep-linked), column templates, and a
"counts match the scope" rule — with the research's explicit warning implemented as a test: the row count
the user sees must equal the count the server filtered, and the same scope must drive any total.

**Status: FIXED 2026-10-15** — backend LANDED 2026-10-13 (commit `daf6eb5`) · review surface built and
traversed 2026-10-13 · **verdict GO given by the owner 2026-10-15** · UI half LANDED 2026-10-15 (this
revision; evidence `audit-2026-10/evidence/wp10-saved-views-ui.json`). The owner approved WP-10 on
2026-10-13 on the same terms as WP-12, so the flow-prototype artefact and its traversal came first, and
no `frontend/src/` file changed until the verdict lifted the freeze. What is in production:

* `persistence/saved_view_store.py` (new) — per-user views in SQLite (refuses `:memory:`), validation
  on write (resource, filter keys **and values**, columns in canonical order, sort fields), a
  **revision** for optimistic concurrency (a stale write is a named 409, not a lost edit), and exactly
  one `default` per (owner, resource) cleared in the same transaction on both the create and update
  paths.
* `api/saved_views.py` (new, `/api/saved-views`) — list/create/read/patch/delete, all scoped to
  `user.sub`; another account's id is **404 not 403**; a write returns the record read back.
* `GET /api/trading/orders` — one scope drives the page, the count and the total. New: `symbol`,
  `side` and `view=` parameters, `total_unfiltered`, `applied_filters`, and
  `scope{resource,user,view_id,view_name,counted_from}`. Explicit filters beat the view's; a view for
  another resource is refused rather than reinterpreted; another account's view is 404.

**Verified:** `tests/unit/test_saved_views_are_scoped_and_counted.py` **19/19**, with **nine injected
defects producing nine failures** (view readable by another owner; unhonoured filters stored; revision
ignored; default not cleared on create; default not demoted on promote; total measured before
filtering; filters not echoed; another resource's view applied; explicit filter losing to the view's).
The counts-match-the-scope assertion checks the response's **own rows** against its **own echoed
filters** — a browser-side filter cannot make that claim, which is why the scope is echoed at all. One
harness mistake was caught and fixed: an injection aimed at the update path while the test exercised
only the create path proved nothing, so the test now covers both. `gate_a_auth_coverage` 141 files
PASSED, `gate_e`, `gate_j`, `test_core_router_registry` 12/12, ruff clean.

**The review surface, and its traversal.** `docs/audit/prototypes/WP-10-saved-views/saved-views.html` —
one self-contained file (inline CSS/JS, no server, no build, no network), **12 scenes** over the landed
contract: measured blotter, filtered (the counts rule demonstrated), 0-match, loading, store-unavailable,
view-applied with an explicit-filter override, the save modal, a refused save, the views list, a
stale-revision conflict, another account's id, and column configuration. Its palette is copied from
`frontend/src/index.css`; its fixtures are shaped like the store's real records; the rail beside the frame
is developer-only (scene/role/density/stage controls, mocks-and-proof-boundary, transition notes, verdict
export).

`audit-2026-10/browser/wp10-traverse.mjs` — this flow's **own** checks, 61 of them, because WP-12's
harness checks WP-12's properties and only the *approach* is reusable. **PASS, exit 0**: 12/12 scenes,
0 page errors, 0 console errors, 0 off-file requests, no unmeasured value in any scene, the three density
tiers at **28 / 40 / 52 px**, Escape closing the modal with focus back on its opener, the width readout
warning and clearing, and the export reporting 12/0 for a full session but **3/9 after a fresh load with
three scenes touched** — so the field is derived, not a constant. The **counts rule is read back from the
rendered DOM**, all three numbers: shown = rendered rows = the response's `count`; the middle number =
the *scope* total, not the book; the last = `total_unfiltered`; monotone; and the 0-match scene keeps
`0 / 0 / 7`.

**Running it found two defects and two harness gaps.** (a) The **Review panel** opener was fixed at the
bottom-right in every state — over the blotter while collapsed, over the panel's own export area while
open; it now renders only while collapsed, on a reserved strip (`body.rev-collapsed .shell{padding-right:36px}`),
with the collapse control in the panel header, and four checks measure those geometries. (b) The harness's
first reader took only the **first** number of the counts line: an injected mutation that printed the whole
book in the middle position **survived**. It now compares all three against their own response fields —
the same defect class the flow is about. (c) `window.__state` does not exist (`state` is a global *lexical*
binding), so the reader silently filtered with `{}` and compared the DOM against the unfiltered response:
a check that could not fail. (d) The export check initially ran after the traversal had opened every scene,
where any constant would have passed; it now also runs on a fresh session with three scenes opened.

`audit-2026-10/browser/wp10-inject-ui-defects.py` writes a disposable copy to `/tmp` with **15 defects
injected one at a time** (counts line paged from one set and totaled from another, 0-match claiming an
empty account, unavailable printing a zero and claiming absence, loading printing `0`, the explicit filter
losing to the view, Escape not closing, promax losing its row height, the export claiming every scene
opened, the conflict losing its code, a foreign id becoming a claim of absence, the opener floating back
over the frame, a hidden panel claiming to be open, a leaked `undefined`, a stylesheet reaching for a font)
— **15 caught, `bad: 0`**, each naming the check that caught it.
Evidence: `audit-2026-10/design/wp10-prototype-traverse.json` (PASS 61/61), `…-injected.json`
(15 injections, 0 survived) and three frames. `audit-2026-10/bootstrap.sh` now also extracts the chromium
shared libraries the harness needs (into `/tmp/al2023`, not tracked) and runs both commands.
**The verdict and the UI half (2026-10-15).** The owner's verdict on the traversed flow was **GO**, which
lifted the freeze on `frontend/src/`. The half that was not built is now built, to the prototype's own
copy and rules:

* `frontend/src/lib/savedViews.ts` (new) — the `/api/saved-views` client, typed to the store's record,
  with `classifySavedViewError` mapping the four named refusals (409 `revision_conflict`, 400
  `invalid_saved_view`, 503 `saved_view_store_unavailable`, 404 not-mine-not-absent) onto kinds the UI
  renders as distinct sentences.
* `frontend/src/components/SavedViewsBar.tsx` (new) — the picker ("(no saved view)", defaults marked),
  the save modal (name, make-default, a summary of the filters and columns being stored; a refused save
  keeps the modal open and prints the server's message), column configuration (the canonical seven, in
  canonical order, canonical-filtered on the way out so click order cannot reorder the selection), the
  manage list (revision shown, make/un-make default through PATCH with the read revision, two-step
  delete), and the store-down banner: **absence, never an empty picker** — "This is not a claim that you
  have no views." Escape closes a modal with focus back on its opener. The default view is applied once
  on first load — that is what "default" means — and the picker always clears it.
* `frontend/src/pages/Orders.tsx` — symbol and side filters join the status tabs as **query parameters**
  (server-scoped; an unfiltered read still sends exactly `{limit, offset}`), the applied row renders the
  server's own echo (`applied_filters`, `scope.view_name`) rather than local input state, the counts
  line prints the response's own three numbers — `N shown · M match this scope · T in the account` — and
  while a read is in flight, failed, or carried no scope it prints "count not measured", never a zero.
  "0 match this scope" (which names the account total and offers the way back) and "the account is
  empty" are different renderings and cannot be confused. The table renders exactly the selected
  canonical columns plus a permanent actions cell; the prototype's blotter carries no Type/Filled
  columns, and those cells live behind Inspect on the order detail page.

**Verified (UI half).** `frontend/src/test/wp10_saved_views_on_the_orders_blotter.test.tsx` (new) — 12
cases over the real page and bar: the counts rule read back from one response (rows == count), the
server echo rendered instead of local state, explicit filters travelling alongside the view, 0-match vs
empty account, no zero while loading, absence-not-empty on store-down, default auto-apply with the
view's columns, save reads back, refused save keeps its modal, the named 409 with a list re-read, and
canonical column order enforced into the headers. The pinned `orders_truthful_state.test.tsx` 3/3 stays
green (the bounded-page contract is untouched), `a11y_debt_is_accurate` passes with the two new files
carrying **zero** eslint a11y violations (five found during the work were fixed, not ledgered), tsc
clean, `vite build` clean, size ratchet unchanged at its 1287/97 baseline, colour ratchet unchanged at
456/76, full frontend suite 4429 tests with the a11y ledger gate green.

**Verified (live, end-to-end).** Against the running backend on :8000 with a **real redis-server** (the
sandbox had none; redislite's bundled binary served at localhost:6379 with the configured requirepass,
so the fail-closed revocation path ran for real rather than being bypassed): two fresh accounts, 9/9
server groups — empty list, create-reads-back, `orders?view=` echoing scope and filters with
count == own rows ≤ total ≤ book, explicit `side` riding alongside the view, foreign id 404 (not 403) on
both routes, stale revision a named 409, invalid value a 400, another resource's view refused by the
blotter, delete then 404 — and with 8 seeded trades under the account's real UUID, 5/5 counts-rule
groups: `count(2) < total(8) == book(8)` under `limit=2`, a symbol view at `count=3 total=3 < book=8`
with every rendered row in scope, and the prototype's exact 0-match scene `0 / 0 / 8` against a
non-empty book. Backend tests re-run in this environment: `test_saved_views_are_scoped_and_counted.py`
+ `test_review_surfaces_are_served_in_the_app.py` **43 passed**. Evidence:
`audit-2026-10/evidence/wp10-saved-views-ui.json`.

---

### WP-11 — A workspace composition that adds panels to the engine that exists

**Flow:** operator → arrange linked market/execution/risk panels and have the layout survive a reload ·
**Group:** 0 · **Evidence:** research C01–C04, C06, C11, X6; this audit's F-41 (26 pages with no live
surface) and DISPLAY-PLAN's 12 page-class compositions ·
**Approval:** **yes** — this is the largest UI change in the merged set

**Current code facts.** `hub/workspace.ts`, `workspaceStore.ts` (schema versioning, retained surface
metadata, dropped-entry reasons), `panelSchema.ts`, `layoutStrategy.ts` and `lib/densityPref.ts` exist with
their own tests (`workspace_engine.test.ts`, `hub_layout.test.ts`, `hub_a11y_reaches_the_plane.test.tsx`,
`density_is_not_a_dead_control.test.ts`). The research explicitly refuses to propose a second engine.

**Change.** Extend the existing engine with the DISPLAY-PLAN panels, link groups with per-parameter scope
(research C02: "a symbol change updates opted-in panels only; order submission never occurs"), layout lock
+ named layouts + restore, and the density floor preserved. **No new workspace module.**

**Status: NEEDS-DESIGN-APPROVAL** — the required artefact is a `flow-prototype` review surface covering
approve/revise/reject with notes; the research packet's own `HOPEFX_Institutional_Workspace_Prototype.html`
demonstrates four of the eight flows and is a **local artifact, not committed here**, so it must either be
brought in or rebuilt under `docs/audit/prototypes/` before implementation.

---

### WP-12 — Alert → incident → trace, with the context preserved

**Flow:** operator → go from a fired alert to the cause and back without losing filters · **Group:** 2 ·
**Evidence:** research C15, §6 (Operations row); this audit's F-41 (`/observability` has 2 tables and 20
canvases but no time range, no variables, no drill-down) and the Grafana/Metabase pattern already in
`RESEARCH-notebook.md` §1.4 ·
**Approval:** none for the backend (alert rules already exist: `/api/superadmin/alerting/rules`,
`/api/observability/alerts`); approval for the inspection UI

**Status: APPROVED 2026-10-13 and being absorbed into production.** The verdict was *approve* (the
approver is the platform owner; the question and its options are recorded in the prototype's README §8).
What landed in this commit:

* **The acknowledge control is real.** It was the honest hole in the artefact — the README's mocks table
  said the API had no acknowledge route, so the control either got a backend or got dropped. It now has
  `POST`/`DELETE /superadmin/alerting/fired/{event_id}/acknowledge`, and the write is a WATCH/MULTI
  read-modify-write so an alert firing concurrently cannot be erased by the acknowledgement (bounded
  retries, then a named `history_write_conflict` — never a silent success). The first acknowledgement
  stands; a second operator is told who saw it first. A write that did not land is a 503 —
  `incident_not_acknowledged` with the reason — and the substitute client is refused, because an
  acknowledgement inside an in-process fakeredis is not a record.
* **The flow, in `frontend/src/pages/`:** `AlertIncident.tsx` (the page: what fired, the `unstated` panel
  given the same weight, the rule including the deleted one, inline acknowledge with withdraw, silence as
  a modal commitment on the rule) and `AlertRuleIncidents.tsx` (the return trip). Routes
  `/alerting/fired/:eventId` and `/alerting/rules/:ruleId/incidents`, both `superAdminOnly`.
* **The entry point is a real link.** `AlertingSection`'s fired rows now carry an `<a href>` to the
  incident — and the same pass fixed a live frontend defect: the table declared `name`/`message`/`value`,
  none of which the writer stores, so it rendered an **empty Rule cell and an em dash for every row** on a
  store that was answering correctly.
* **Scope survives the round trip.** The dashboard's open section is now in the address (`?section=`),
  which it never was — so "back to the fired list with the filters you had" is a link, not a guess. The
  fired tab gained severity/rule filters read from the URL, and a count line that refuses to print a
  number when the store was unreadable.

**VERIFIED 2026-10-13 (`57c7ce0`) — this section's earlier warning is resolved.** The environment was
rebuilt (`audit-2026-10/bootstrap.sh`) and the flow executed: **14 backend tests** for the acknowledge
contract (69 passed across the four alerting/redis/auth suites), **tsc exit 0** after fixing **six** type
errors I had introduced by inventing props instead of reading them (`Surface` has no `right`, `accent` or
`noPad`; `SurfaceBody` has no `role`), the **full frontend suite 234 files / 3316 tests** passing, and
**13 new frontend tests** for the two pages in `src/test/alert_incident_flow.test.tsx`. `docs/API_ENDPOINTS.md`
regenerated for the acknowledge routes. The prototype directory was then deleted, per its own README's
term: the flow is absorbed and executed, and a throwaway review surface left in the tree is how it ends
up imported by production code. The reusable half survives — `audit-2026-10/browser/prototype-traverse.mjs`
takes any prototype path through the `PROTOTYPE` environment variable (WP-10's own surface answered with
`wp10-traverse.mjs` rather than by reusing these checks, because the properties differ) — and the approval
record plus its evidence stay in this backlog, X23, and `audit-2026-10/design/`.

**Historical note (kept because it is the reason the environment file exists):** This environment has no interpreter: `.venv` and
every `node_modules` are excluded from workspace snapshots, so after the sandbox was recycled nothing
could be executed. The committed state is therefore *statically* checked (AST parse, 14 routes listed,
brace balance, every edit anchored on text read from the file) and **not executed**. To close it:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
(cd frontend && npm ci)
.venv/bin/python -m pytest tests/unit/test_an_incident_is_not_an_empty_store.py -q      # + the new ack tests
(cd frontend && npx tsc --noEmit && npx vitest run src/test/)
```

Then the browser pass this repository requires for UI work (`audit-2026-10/browser/`), the vitest files
for the two new pages (reachable row → anchor; unreadable ≠ empty; ack failure never reads as success),
and the prototype directory's deletion — deliberately deferred until the production pages have been run,
because deleting the only traversable artefact before the flow has ever executed would leave nothing to
compare against. Until those run, treat the UI half as **written, not verified**.
**Approval artefact:** `docs/audit/prototypes/WP-12-alert-to-incident/` — `alert-to-incident.html` (one
self-contained page: no server, no build, no network) and its `README.md` (compact working brief,
state-and-transition map, container decisions, motion and haptic tables, mocks-and-proof-boundary, the
states marked N/A with reasons). Built to `.claude/skills/flow-prototype` v2.0.1 against the **live**
contract landed above, so every fixture is a response body measured on 2026-10-13 rather than an
invention. **The verdict is the open item** — approve / revise / reject. Nothing in `frontend/src/`
changes until then, and this directory is deleted on approval: no prototype route, control or mock
adapter may survive into production.
**It is traversed, not just written.** `audit-2026-10/browser/prototype-traverse.mjs` loads the page from
disk and opens all ten scenes, and its **28 named checks** produce a verdict: the real artefact runs
**PASS** (exit 0) — 10/10 scenes, 0 page errors, 0 console errors, 0 off-file requests, the row button and
the row each render once, the export reports the 3 scenes actually opened out of 10, the trader role is
refused by name and is *not* shown a measured zero, and the three density tiers render at exactly
**28 / 40 / 52 px**. The gate's ability to fail is measured, not assumed: `audit-2026-10/browser/prototype-inject-defects.py`
writes a disposable copy of the page to `/tmp` with six defects re-introduced (the row double-fire, the
wrapping/auto-layout grid, the hard-coded scene list, a leaked `undefined`, the responsive column rule
removed, the pre-fix two-line row, and the pre-fix floating opener) and the same harness returns
**FAIL, exit 1**, nine failure lines naming all seven.
Evidence: `audit-2026-10/design/wp12-prototype-traverse.json` (PASS) and
`…-injected.json` (FAIL), plus three rendered frames in the same directory.
**Six defects were found by running it and fixed** — the row fired two handlers; the "scenes traversed"
field was a constant that claimed all ten; the clipboard fallback wrote a machine payload into the
reviewer's own notes; five columns squeezed to ~26 px cells and h-scrolled at 375 px; the frame
labelled 1440 was really 1580 (or 1260 with the review layer open), i.e. a viewport control whose
readout did not match what rendered; and the fixed **Review layer** opener was parked over the topbar of
the product (measured x 1445–1568 against the identity chip at x 1526–1665), so the opener now renders
only while the panel is collapsed and the close control sits in the panel header. The last one is now a live stage readout that warns when the
window is too narrow to show the declared frame — and the harness proves it warns *and* clears.
The backend half is what the approval did not cover: the alert rules, the fired list and the history already existed, so reading one incident and its rule is a read path over an existing store rather than a new contract. Landing it also turned up **F-50** and the reason `/alerting/fired` answered `404 unknown_incident` on a store that was never connected.

---

### WP-13 — Both spellings of a namespace reach it during warm-up (F-51)

**Flow:** operator → open an exempt surface (billing, plans, admin) while the engine is still initialising, from a
client that uses the versioned path · **Group:** 2 (how the platform is run and measured) ·
**Evidence:** F-51 (confirmed, measured in both states), F-34 (warm-up measured at 15 s by design and 50 s cold) ·
**Approval:** none — a defect in a control, repaired inside it, with the gate's floor asserted rather than assumed

**Current code facts.** `core/middleware.py::_STARTUP_GATE_ALWAYS_ALLOW` lists 19 prefixes, 15 of them
`/api/<namespace>`, and `dispatch` matches them with `path.startswith`. Every `/api/v1/<namespace>` alias
registered by the `core.router_registry` alias loop therefore fell through to the 503 branch.

**Change.** `_with_v1_aliases()` derives the v1 spelling of each `/api/...` entry (computed once, import-time) and
`dispatch` matches the derived tuple. Nothing is widened: `_STARTUP_GATE_FLOOR` still floors every other `/api`
path, and a test asserts that rather than trusting it.

**Acceptance test — the property and the control.** `tests/unit/test_the_startup_gate_serves_both_forms_of_a_namespace.py`,
**10 tests**: an allow-listed namespace is served in both spellings before initialisation; a namespace whose v0 form
is *not* exempt stays 503 in both spellings; the expansion touches only `/api/` entries, is idempotent, and leaves
no exempt entry without its alias; and the injected control — the effective list reset to the original tuple — puts
the v1 request back to 503.

**Status: LANDED (see §5).**

---

### F-51 — read-only surfaces that need an authorized action path (2026-10-13)

**Measured, not inferred.** The platform is *not* mostly read-only: 107 of 125 screens issue writes,
and 536 of 1 239 canonical `/api/*` routes the app serves are writes (measured 2026-10-13 with
`iter_api_routes`; the earlier "476 of 1101" came from an ad-hoc walk that is not in the repository —
see report §1.1, where all three populations are named rather than averaged). The gaps are specific, and they were found by cross-checking
the three inventories against each other:

| Finding | Evidence | Severity |
|---|---|---|
| `api/superadmin/trading_oversight.py` is 5 GET / 0 write — a superadmin can see every account's exposure and cannot act from that module | AST route walk | High (operational) |
| 56 of 476 write routes have no frontend reference; most are correctly server-only (Stripe webhook), but these are not: `DELETE`/`PATCH` `/api/trading/positions/{id}`, `POST` `/api/admin/risk-settings`, `DELETE` `/api/billing/payment-methods/{id}`, team member `DELETE`/`PATCH` | route tails vs frontend source | Medium |
| The AI Hub's action surface is 4 write routes (explanation, review-task create, decision, tool call) and its ToolBus is fixed read-only. The hub proposes and asks; it does not operate | `api/ai_core_actions.py`, `ARCHITECTURE.md` | High (this is the owner's question) |
| A first-pass measurement claiming 35 display-only screens was **wrong** — it missed typed write helpers such as `superadminApi.setFeatureFlag`. Corrected to 3 | see report §1.1 | correction recorded |

**The distinction that governs the fix.** Read-only is correct for audit, evidence, transparency and
compliance. The requirement is not "more writes" but an authorized action path: deadline, observation
before completion, actor recorded, refusals named. `WP-12` established the shape for incident
acknowledgement; the device framework (below) generalises it.

### Device and geospatial framework — registered 2026-10-13

Implements the owner's `97811d4` spec (20 DEV + 8 GEO contracts) as a library: 13 modules under
`devices/`, **126 executed tests in 7 files**, 7 gate rows in `docs/GATE_EVIDENCE.toml`. Full report:
`audit-2026-10/DEVICE_GEO_FRAMEWORK_2026-10-13.md`.

**Extended** for the owner's `cc1befe` (EXT-121–160): `devices/location.py` and
`devices/maplayers.py` add the map/location cluster — permission states, validated coordinates,
bounded follow, trajectories with gaps, scoped location shares, watches that do not back-fill,
layer attribution/terms enforcement, live-layer budgets, imagery catalogue queries, band
inspection, scene comparison, and connector lifecycle with retirement that names its replacement.
Framework total: **177 tests across 8 files**, all passing. Report §5.

**Operative layer — added 2026-10-13** (the owner's "be operative" instruction). The framework
could describe, authorize and refuse; it could not *do* anything. `devices/execution.py` adds the
`Executor` protocol, the `Actuator` loop and the `OperationLedger`; `hopefx.job_runner` is a new
`SERVICE_VERIFIED` adapter class whose job-type allowlist is **read from
`RunnerJobRequest.model_fields`** rather than restated; `api/devices.py` is an 8-route sub-router
whose acting endpoints are superadmin+2FA; `frontend/src/pages/superadmin/DevicesSection.tsx` is
the tab that operates it. **Five injected defects detected** (completing without an observation;
removing the approval pre-flight; downgrading the acting endpoint's auth; unregistering the router;
restoring the hand-written extension list), tree verified byte-identical. 29 + 27 = 56 new backend
tests, 7 new frontend tests. Report §7.

**The four defects the owner reported are fixed and asserted** (report §6): a rejected `play()` is
displayed rather than swallowed; the advertised extensions derive from the parser's single source;
`(0,0)` is accepted as the real coordinate it is, with absence represented by `None`; and an
unmeasured or incomplete layer cost is `None` with its own state rather than `0.0` or a partial
total labelled "estimated".

**Still not done, and tracked here so it is not mistaken for finished:** no persistence for the
operative surface (F-52), no live device adapter or geospatial provider (catalog is 5 `spec_only` +
2 `simulator_verified` + 1 `service_verified`, **0 `hardware_verified`**), the whole map surface is
still unimplemented, and the trading/administrative action gaps above remain unfixed.

### F-52 — the operative surface has no persistence (2026-10-13)

**Measured.** Registry, grants, dispatcher action store and the ledger are in-process: a restart
loses the platform's view of what was operated. Jobs themselves survive on the runner and can be
re-read by id, and `api/devices.py` says so in its own payload rather than implying a history.
**Not patched** because the honest persistence model is a decision, not a patch: which store (the
platform's database, the runner's own records, or both), what the action record must retain to stay
auditable (parameters, gates, observations, refusal reasons, caller), and how a restart reconciles an
action that was in flight. The refusal-to-pretend is already correct; what is missing is the store.
**Severity:** medium (operational), and it is the first thing that makes the operative surface usable
across deploys.

### F-53 — packages registered as measured, with an open review question (2026-10-13)

**Fixed, with the question surfaced.** `gate_package_ownership` was red at `2c44b25` with 23
violations: `devices/` was never registered (its own tests and `api/` import it), and `persistence/`
and `migrations/` had no entry at all. All three are registered now, and `devices` carries
`forbidden_importers = [brokers, execution, risk, strategies, backtesting]` so a device adapter
cannot reach an order. The remaining edges are recorded **as measured, not endorsed**: `social/`
imports `database` directly (15 sites), and `core/`, `execution/`, `brokers/` and `tests/` import
`persistence`. Whether the approval store should be reached through a repository layer rather than
imported by four packages, and whether `social/` should hold a direct database handle, is an
architectural decision for the owner. Recording the edges is what makes the question visible; leaving
the packages unregistered made the gate red and proved nothing.

### F-54 — controls that were red before this work (2026-10-13)

Four blocking controls failed at `2c44b25`, verified against a pristine worktree: the emoji ratchet
(4 characters in the hub's transport controls), the size ratchet (1 283 against a baseline of 1 275,
from eight numeric spacing utilities in four pages), `test_one_declaration_of_the_frontend_artifact`
(the committed build output had no `assets/`), and `gate_package_ownership`. All four are repaired
(report §8) and each repair is why the figures above can be stated. Recorded here because "the gates
pass" was not true of this branch before this turn, and a green summary that does not say so is how a
red control becomes invisible.

**The full backend suite, measured for the first time (2026-10-13).** `python -m pytest tests/ -q`
over the whole tree, to completion: **28 594 passed · 75 failed · 82 skipped · 2 xfailed · 1 error in
42 min 15 s** (`/tmp/full_backend_suite.log`; the archive's own denominator was *unknown* before this —
MC-13's last line says so, and it is corrected now). The run was started before the F-49 and register
repairs landed, which is why six of its failures are `test_correction_register_gate.py` — those are now
**24/24** — and two are `test_api_endpoint_doc_is_generated.py`, now **9/9** against the regenerated
`docs/API_ENDPOINTS.md`. The remaining **67** are pre-existing, and the point of listing them is that a
number like "75 failed" is only useful with the queue attached:

| 11 | `tests/unit/test_crash_recovery.py` |
| 10 | `tests/unit/test_capability_broker_audit.py` |
| 6 | `tests/unit/test_image_provenance_hardening.py` |
| 4 | `tests/unit/test_market_adapter_fill_integrity.py` |
| 4 | `tests/unit/test_execution_coverage11.py` |
| 4 | `tests/unit/test_audit_caller_inventory.py` |
| 3 | `tests/unit/test_immutable_deployment_release_gate.py` |
| 3 | `tests/unit/test_failed_migration_refuses_to_start.py` |
| 2 each | `test_two_factor.py`, `test_order_intent_journal.py`, `test_migrated_schema_matches_models.py`, `test_department_markets_execution.py`, `test_approval_persistence_migration.py` |
| 1 each | `test_trade_executor_comprehensive.py`, `test_the_commands_we_tell_operators_to_run_work.py`, `test_qr_secrets_stay_local.py`, `test_profile_avatar_upload.py`, `test_model_integrity_load.py`, `test_incumbent_accuracy_is_not_a_bar.py`, `test_executor_risk_wiring.py`, `test_docs_registry.py`, `test_component_skill_weighting.py`, `test_ci_deploy_evidence.py`, `test_capability_reference_vertical_slice.py`, `test_audit_fixes.py`, `tests/integration/test_record_routes_resolve.py` (F-57) |

Not one of these is a *new* observation about the platform: each was already failing before this turn,
and the value here is the denominator and the grouping.

**Progress against that queue (2026-10-13, latest):** 28 of the 76 nodes are explained *and* fixed —
6 `test_correction_register_gate.py` (24/24), 11 `test_crash_recovery.py` (**F-58**, 20/20 with the
app's store wired first), 10 `test_capability_broker_audit.py` and 1
`test_capability_reference_vertical_slice.py` (**F-59**, 51/51 across the capability files). The
remaining ~48 are **not** claimed: several are known to pass alone and fail in a batch, which is where
F-58 and F-59 both came from, and each remaining family gets a measured diagnosis rather than a guess.
Every one of them gets fixed, not noted — that is the owner's 2026-10-13 instruction, and the sweep of
a class (report §10) is the precedent for what that looks like when it works. The two largest families
(crash recovery, broker capability audit) were named as families because each was plausibly one root
cause, and each turned out to be exactly that.

**The gate sweep, separately.** Enumerating the gates with `ls scripts/ci/gate_*.py` and running all
nineteen bare left two red. `gate_d_model_accuracy.py` was a real defect and is fixed (**F-60**).
`gate_candidate_model.py` raised `ModuleNotFoundError: No module named 'ml'` when run bare: CI sets
`PYTHONPATH: .`, so its red state is *by design* — but its **bare** red state was an import error, not a
refusal, and that is fixed (**F-61**): the gate inserts the repository root itself and now refuses the
candidate by name from any working directory. With that, the sweep of nineteen gates has no unexplained
red state left: the remaining bare refusals (Gate D without live evidence, the candidate gate without a
candidate) are the gates doing their job.

## 4. Deliberately not in the backlog

| Item | Why it is excluded |
|---|---|
| Density-token renames ("comfortable/compact/expert") | X7: the current names are contractual (`densityPref.ts`, the data-route ultra floor). Renaming is a design decision with no measured benefit |
| Any competitor screenshot corpus / density benchmark | Research §2 and §9 item 8: needs licensed sessions and normalised geometry; not obtainable here |
| Live OANDA / broker execution readiness | Owner decision; this environment has no broker and the audit is forbidden from enabling live trading |
| Replacing panels with AI-generated content | Research §10A prototype labels its AI/feed placeholders as unmeasured; generating plausible numbers would violate rule 2 |
| Removing endpoints or pages with no caller | The instruction is explicit: do not remove — add the displays (WP-08/10/11) |
| A GET route for the kill switch | Not requested by any evidence; the POST-only design is deliberate and untested for POST is out of scope |

---

## 5. What was implemented in this session (evidence manifest)

Recorded per package with the exact commands and their results. Everything below runs against the
rebuilt dev stack (Redis 6.2.14 :6379, `hopefx.db` from `scripts/bootstrap_dev.py`, backend
`uvicorn app:app` :8000, frontend built with `vite build`). Nothing here touches a broker, a live flag or
real money.

| Package | Deliverable | Verification | Status |
|---|---|---|---|
| WP-01 | `hooks/useApi.ts` `send()` takes `signal` + `hubContext` and puts `hub_context` in the body; `components/ai/AIChat.tsx` non-stream branch owns an `AbortController` (`streamAbortRef`, `setCanCancel(true)`) | `frontend/src/test/chat_send_carries_context_and_abort.test.ts` — 4/4 pass; **injected defect:** both source files reverted to `b26ec0a` → 2 failed / 2 passed, then restored and verified by `sha256sum -c`. `npx tsc --noEmit` clean; `npm run build` completes (it fails at `b26ec0a` with TS2345 at `AIChat.tsx:344-345`). Commit `b0345e7`, pushed. | **LANDED** |
| WP-03 | `database/models.py` `Follow` + migration `e7f8a9b0c1d2`; `social/profiles.py` `ProfileStore` / `FollowStore`; `api/profiles.py` one `PublicProfile` builder, persistent `PUT /me`, relation-backed counters, 404/503 refusals; `pages/Profile.tsx` canonical names, sub-collection fetches, absent-not-zero stats | `tests/unit/test_profile_contract_and_follows.py` 16/16; **negative control** with `api/profiles.py` reverted to `b26ec0a` → 1 failed / 14 errors, and a live pre-fix client: follow of a ghost id `200 {"followed": true}`, two follows counted 3, real account id → 404. Frontend `profile_reads_the_contract_it_is_sent.test.tsx` 11/11; **negative control** (pre-fix page + pre-fix payload) rendered `a[href="/profile/undefined"]` and `Invalid Date`. Live dev-stack walk: `is_following` false→true→false, anonymous `null`, PUT /me read back from SQLite, ghost follow 404 with no counter change, `country: ""` → 422. Also `test_profile_avatar_upload` 3/3, `test_api_endpoint_doc_is_generated` 10/10 after regenerating the doc, `pages_register_profile_watchlist` 58/58, `tsc` clean, `npm run build` ok, `doc_metrics --check` 0 drifted. Commit `c29c5de`, pushed. | **LANDED** |
| WP-04 | `api/performance.py`: `PublicPerformance` gains `equity_samples`, `total_trades`/`win_rate`/`max_drawdown_pct` become `int\|None`/`float\|None`; new `_db_closed_trade_pnls()` (None = store unreadable, `[]` = readable and empty); `_db_trade_count()` inherits it; `_compute_public_stats(curve, closed_trade_pnls=_UNSET)`; `GET /api/performance/account` counts the same merged rows `/api/trading/trades` lists. `pages/LandingPage.tsx`: `Closed trades` + `Equity samples` columns, `Live data` badge requires a measured sample, `title` carries the payload note | `tests/unit/test_public_stats_count_trades_not_samples.py` (10) + `test_account_performance_counts_the_same_trades.py` (7) + revised `test_public_performance_counts_closed_trades.py` (9) → **26 pass**. **Negative control:** `api/performance.py` reverted to `5ccfe49` → 16 failed / 1 passed, restored and verified with `sha256sum -c`. Live workflow check `/tmp/wp04_live2.py` (trader login, 3 synthetic closed trades written **through the ORM**, dev `hopefx.db`): pre-fix-style flat baseline published `1 trade/win_rate 0.0` → now `0/None`; with trades `total_trades == 3 == len(/api/trading/trades?status=closed)` and `win_rate 66.7`, agreeing with an independent `SELECT COUNT(*) WHERE status='CLOSED'`; `/api/performance/account` agrees (3); rows removed, all counts back to 0. Store-unreadable path measured live (`total_trades: null` + "could not be read", not 0). Frontend `landing_stats_name_their_units.test.tsx` 5/5; **negative control** rendering the pre-fix page with the pre-fix payload printed `bar row = "Total trades138" \| 'Live data' badges = 1 \| 'Equity samples' labels = 0`. Related suites 230 passed / 1 skipped; `docs/API_ENDPOINTS.md` regenerated (1 row); `tsc` clean; `npm run build` ok; `doc_metrics --check` 0 drifted. Commit `53bdd6d`, pushed. | **LANDED** |
| WP-05 | `auth/service.py`: rotation grace window (`_rotation_grace` + lock; `_rotation_grace_seconds()` reads `REFRESH_ROTATION_GRACE_SECONDS` per call, `0` = strict single-use; expired entries evicted on write; capped at 2 048; `get` returns a copy; `logout` pops the presented hash and purges the user, `logout_all` purges) and the replay branch that answers a just-rotated token with the same pair. `auth/router.py`: the refresh route resolves body and cookie separately and retries **once** with the cookie when the *body* token is refused — one direction only. `frontend/src/hooks/useWebSocket.ts`: the handshake calls `authApi.restoreSession()` instead of its own `fetch`. `.env.example` + `docs/API_REFERENCE.md` document the contract. | `tests/unit/test_refresh_rotation_is_idempotent.py` **13/13** (StaticPool in-memory engine — the route runs the service in `asyncio.to_thread`). **Three injected defects, three distinct failure sets:** drop `is_revoked=False` → **10 failed / 3 passed**; window never expires → **1 failed**; `_rotation_grace_purge` a no-op → **2 failed** — and *the first draft of the suite passed with a dead purge*, which is why those two tests exist. **Revert controls:** whole `auth/service.py` at `dc2efab` → 13 errors (implementation absent); whole `auth/router.py` → **1 failed** (cookie healing). Client: `only_one_refresh_per_page_load.test.tsx` 3/3 with the fix, **3 failed** pre-fix with `axios: 1, fetch: 1: expected 2 to be 1`, the axios refresh held open so the handshake lands mid-rotation. Live `/tmp/wp05_live.py` on the restarted dev stack: **13/13 PASS** (racing refreshes 200/200 same pair; rotate-again 200; replay refused 401 after 35 s; stale body + valid cookie 200; logout 200 then 401; garbage 401). Regression: all `tests/unit/test_auth_*.py` + `tests/integration/test_auth_flow.py` + doc suites → **367 passed / 11 skipped**; touched frontend suites 97 passed; `tsc` clean; `npm run build` ok; `doc_metrics --check` 0 drifted; generated endpoint doc unchanged. Contract change recorded as X9; the WP-03-stale a11y fixture repaired (X10). Commit `8d73170`, pushed. | **LANDED** |
| WP-06 | **Mechanism resolved:** `frontend/tailwind.config.ts:25-49` maps the neutral ramps to literal hexes, so `text-slate-100` = `#e8e6e1` in both themes (1.12:1 on the light ground, 15.28:1 on the dark one). **(a)** 13 sites in 8 files → `text-strong`: `PageHeader.tsx`, `MetricCard.tsx`, `Modal.tsx`, `SuperAdminDashboard.tsx` (h1 + panel title), `Wallet.tsx` (h3), `PnLDashboard.tsx` (P&L value), `Trade.tsx` (mid price + Balance/Equity/Free Margin), `Watchlist.tsx` (symbol + mid). **(b)** `scripts/frontend_light_palette_ratchet.py` + `docs/FRONTEND_LIGHT_PALETTE_DEBT.json` (137 uses / 33 files, may only fall; tests excluded). New probe `audit-2026-10/browser/theme-legibility.mjs`. | Rendered before/after, both themes, 23 targeted elements on 6 routes: light **17 below floor → 5** (the 5 are the `--bull` 3.69:1 F-38 band, left for (c)); dark 0 → 0 (23/23 pass, worst 5.19:1, titles 15.28 → 17.92:1). JSONs: `colour/theme-legibility-{before,after}-{light,dark}.json`. Unit gate 8/8; **negative control** (three components at `dc2efab`) → 3 DOM tests fail, 5 arithmetic tests still pass. Ratchet control: injected class → `--check` exit 1 `RISE PageHeader.tsx: 1 -> 2`; restored → exit 0. Full frontend suite **232 files / 3 304 tests passed**; `tsc` clean; `npm run build` ok; `doc_metrics --check` 0 drifted; hex ratchet banked (1515/169). Also repaired a neighbour test left red by WP-01 (`ai_chat_attaches_images_and_names_its_model.test.tsx`, 14/14). Commit `00132e1`, pushed. | **(a)(b) LANDED** · (c) NEEDS-DESIGN-APPROVAL |
| WP-02 | `pages/Portfolio.tsx` tri-state figures (`measured()`, `StatTile.measured`, `data-measured`, "Not measured" title), percent fields formatted in the endpoint's own units, CVaR signed as a loss; `components/charts/EquityCurveChart.tsx` header stops defaulting Return/Max DD to `0`, drops range-blind precedence and the two hard-coded hexes | `frontend/src/test/portfolio_shows_absent_not_zero.test.tsx` — 6 tests, 6/6 pass. **Injected defect:** both source files reverted to `b26ec0a` → **6 failed / 0 passed**, restored and verified by `sha256sum -c`, then 6/6 again. Neighbouring suites re-run green: `pages_portfolio_performance` 36/36, `metric_drilldown` 11/11. `python scripts/doc_metrics.py --check` → 13 documents · 39 figures · **0 drifted**. Commit `ba3b0cf`, pushed. | **LANDED** |
| WP-07 (step 1) | `api/trading.py` `get_positions` falls back to `Position.timestamp` (and the comment names the source line); `frontend/src/pages/Dashboard.tsx` row gains a real `/positions/<id>` anchor (the `onClick`/keyboard handler is unchanged) and uses `fmtDateTime` instead of `new Date(...).toLocaleString()`; `frontend/src/lib/utils.ts` `fmtRelative` returns `—` for an unparseable time. New: `frontend/src/test/a_position_row_carries_its_own_address.test.tsx`, `tests/unit/test_position_projection_keeps_what_the_broker_recorded.py`, `audit-2026-10/browser/drilldown-proof.mjs`, `audit-2026-10/drilldown/` (before/after probe JSON, `links.json` re-runs, screenshots). | **Row-level probe:** `/dashboard` 2/2 rows clickable-with-no-anchor + 0 anchors → **0 + 2 anchors**, `/portfolio` 2 anchors unchanged, `/orders` unchanged (step 2's work); click-through renders `opened 11m ago` where it rendered `opened NaNd ago`. **Defect-sensitivity, both halves:** the frontend test **4 of 5 fail** with the two defects re-injected into a disposable copy of the two files (the fifth is the positive control, green in both states), files restored and verified by `sha256sum -c`; the backend test fails on the unpatched projection with `AssertionError: … returned ''`. **Regression:** full frontend suite **233 files / 3 309 tests passed**; backend selection `8 failed, 2 422 passed, 12 skipped` with the patch vs **9 failed** without it (see X12 — the eight are pre-existing, five of them the new F-47); `npx tsc --noEmit` clean; `npm run build` ok; `scripts/doc_metrics.py --check` 0 drifted. | **LANDED** |
| WP-07 (step 2) | `api/trading.py`: `get_orders` body extracted to `_collect_orders(user, status_filter)` and a new `GET /orders/{order_id}` reads through it; order rows now carry `filled_quantity` and `stop_price`. New pages `pages/OrderDetail.tsx`, `pages/TradeDetail.tsx`, `pages/AlertDetail.tsx` (+ 3 lazy imports and 3 gated routes in `App.tsx`, `tradingApi.order`, and a real record anchor on each of `Orders.tsx`, `PriceAlerts.tsx`, `TradeJournal.tsx`; `Orders.tsx` also stops hand-rolling `new Date(...).toLocaleString()`). Tests: `tests/integration/test_record_routes_resolve.py`, `src/test/a_record_page_resolves_or_says_why.test.tsx`. Evidence: `drilldown/wp07b-*.json` + `wp07b-shots/`. | **Row probe:** `/orders` 2 rows / 0 clickable-without-anchor / **2 record anchors** (was 0), click-through to the order record renders filled-vs-ordered; `/alerts` 1 record anchor, click-through renders the whole alert; `/dashboard` unchanged at 2 anchors (no regression). **Ownership verified at the source:** alerts owner 200, another plan-entitled user **404**; journal non-owner **404**. **Regression:** frontend **234 files / 3 316 tests passed**; backend selection `42 failed / 4 322 passed` with the patch vs the **same set** without it (empty diff at 99 failure lines, both runs) — every one in files this package does not touch (crash_recovery 15, graphql_orders_are_gated 13, oanda_paper_clock_full 4, …); `tsc` clean; `npm run build` ok; `doc_metrics --check` 0 drifted. | **LANDED** — `/journal/:id` blocked on **F-49** |
| WP-08 | `api/evidence.py` (new): `GET /api/evidence/panels` and `GET /api/evidence/panels/{panel_id}`; `api/panel_registry.json` (generated, 64 panels / 206 citations); `scripts/build_panel_registry.py` (derives the registry from `audit-2026-10/spec/DISPLAY-PLAN.md`, `--check` mode); registration in `core/router_registry.py` above the `/api/v1/*` alias loop; fail-closed validation at app assembly in `app.py`; new `tests/unit/test_panel_evidence_contract.py`; `docs/API_ENDPOINTS.md` regenerated. | **Assembly control, in both directions.** Baseline imports cleanly; with one panel given a citation to an unmounted route the app **refuses to assemble**: `panel registry cites endpoints the app does not serve: pod-strip-pinned -> /api/this-was-never-mounted`. **22/22 tests**, including four injections — a citation to a route that was never mounted (panel named), deletion of a real mapping target (the panels named are exactly those that cited it), a small-app probe proving the check is discriminating rather than always-failing, and the "broken probe must not read live" path. **Live measurement, correct instrument:** 2 109 API routes → **206/206 citations resolve, 0 unresolved**, against 0/149 with the naive `app.routes` walk (X14). **Reachability, not registration:** a GET through the real app answers **401** (the auth dependency), not the SPA catch-all's `No route for` 404 — the assertion that caught X15. **Regression:** 39-file selection (1 039 tests, every file that imports the app or touches the route table) — **`0 failed / 1 035 passed / 3 skipped / 1 xfailed`** with the package, against `2 failed / 1 011 passed / 3 skipped / 1 xfailed` at the stashed HEAD; the working-tree failures were the stale generated doc, repaired rather than left as a failure worse (X16); the HEAD-side cause is still unexplained and is now recorded as **FINDINGS.md MC-13** — at HEAD the committed doc was up to date, measured directly. **Restore verified** by `sha256sum -c` over all six changed files after the stash/pop. CI gates re-run green: auth coverage, circular imports, broken imports, safety invariants, dead files, doc consistency, import discipline; `gate_package_ownership` exits 1 on **21 pre-existing violations** + 2 `unregistered package` lines = **23 output lines**: `social/profiles.py` **15**, `tests/unit/test_tool_authorization_binding.py` 3, `tests/unit/test_approval_persistence.py` 1, `tests/unit/test_ai_tool_permissions.py` 1, `core/ai_tool_permissions.py:24` 1 — **corrected in WP-09**: this row first said "three", from a filtered `grep`; the gate's full output is 21 violations, and diffing it against a stashed tree shows WP-08 added none — the breakdown was then wrong a second time (`17 in social/profiles.py`), so it is now taken from a grouped count of the gate's own lines: **15**. Worth stating plainly: this gate is **red on the repository as it stands**, so it cannot currently signal a new violation — everything after the first two lines looks the same whether a package adds one or not. `doc_metrics --check` → 13 documents · 39 figures · **0 drifted**. | **LANDED** (backend contract; no display surface — that still needs `flow-prototype`) |
| F-77 | `persistence/risk_decision_store.py` (new): append-only `risk_decisions` (decision id, owner, order id when one exists, symbol/side/quantity/type, outcome, the refusing gate, the gates with each decision and its own reason, an inputs hash that names exactly which request fields it covers, the request ref, the time) plus `risk_decision_links` (order id → the decision that permitted it, insert-once). `api/trading.py`: every pre-trade gate appends its own decision (`_run_gate` / `_run_gate_async` for the checks that run before the risk path, internal instrumentation for the halt flag, the aggregate account check, the order-level size gate and the CVaR gate); `_record_refusal()` writes the refusal and returns the id that goes on the response's `X-Risk-Decision` header; `_record_decision()` writes the permit **before** the broker is asked, and its failure raises so the route answers 503 instead of placing an unevidenced trade; the order is linked after the broker returns. New reads: `GET /orders/{order_id}/risk-decision`, `GET /risk-decisions/{decision_id}`. | `tests/unit/test_a_refused_order_leaves_a_record.py` — **30 tests** (the 30th asserts the two reads are reachable in the assembled app — 401, not the catch-all's 404 — and that an unclaimed path still answers the catch-all); **16 injected defects in a disposable worktree → 16 failures, `bad: 0`** (`audit-2026-10/inject_f77_defects.py`, evidence `audit-2026-10/design/f77-injected-defects.json`); ruff clean; `gate_a_auth_coverage` 141 files PASSED, `gate_e`, `gate_j` PASSED, `test_core_router_registry` 12/12; `docs/API_ENDPOINTS.md` regenerated (+2 rows). Three mutants survived the first round because the recorders had no direct control and one test was vacuously true — all three now fail, and one defect in my own test helper (a leaked monkeypatch that broke four WP-10 tests) was fixed rather than worked around. | **FIXED** |
| F-79 | `audit-2026-10/write_route_reachability.py` (new): the measurement the audit had been quoting a number for without having one — write routes of the **assembled app** (POST/PUT/PATCH/DELETE, dedup by method+path), searched for in `frontend/src` the way a caller writes them (template literals, prefix optional), with an occurrence counting as a **call** only when a call token appears within 300 chars before it (`.post(`/`.put(`/`.patch(`/`.delete(`/`fetch(`/`method: 'POST'`); anything else is a **mention**, its own bucket, because a comment is not evidence a screen reaches a route. `HEADLESS_BY_RULE` classifies server-to-server surfaces with the reason stated, and `--self-test` proves the matcher can say no (a fabricated path resolves to nothing, a route the client posts to resolves to a call site, floors on both files read and routes called). Artifact: `audit-2026-10/source/write-route-reachability.json` — **519 write routes · 328 called · 10 mention-only · 4 headless by rule · 177 unreferenced anywhere (187 with no call site)**. Workstream opened; nothing wired yet, and the section says so. | `tests/unit/test_write_route_reachability_is_measured.py` — **10 controls**, including the buckets-account-for-every-route assertion, the synthetic call-vs-mention control, the rule-narrowness control that pins the 2FA gap, and the artifact-matches-a-live-run control so a stale figure fails instead of shipping; **8 injected defects → 8 caught, `bad: 0`** (`audit-2026-10/inject_reachability_defects.py`, evidence `audit-2026-10/design/reachability-injected-defects.json`), including the prefix-boundary defect MC-16 records (a call to `/…/execution/{id}/execute` was credited to `/…/execution` too, overstating coverage). Two defects were the controls' own: the first mention control **passed vacuously** when every reference was reclassified as a call (it iterated an empty list — now exercised on synthetic sources, with a separate non-empty assertion), and the tool raised `ValueError` on a source outside the repository root (location formatting now falls back to the absolute path). The first rule list also swallowed a real gap by calling every `/auth/…` route "the client's auth layer"; narrowing it is what surfaced `/auth/2fa/{setup,confirm,disable}` — **no caller, no screen**, and F-78's step-up re-proves TOTP, so an operator cannot enrol the second factor the platform asks them for. | **MEASURED** |
| F-78 | `persistence/step_up_store.py` (new): the step-up ledger — `step_up_challenges` (bound to user, session, action, parameters hash, binding hash, scope, nonce hash, expiry), `step_up_proofs` (single-use, with `matcher` + `matcher_kind`, compare-and-set consumption), `step_up_attempts` (**append-only**, one row per factor per attempt with reason, score and matcher) and `step_up_references`; `:memory:` refused in the constructor. `core/step_up.py` (new): the policy (`HOPEFX_STEP_UP=off\|either\|enforce`, an unreadable value fails closed to `enforce`), the challenge/verify/consume flow, structural liveness (≥3 frames, frames must differ), the pluggable `FaceMatcher` seam (name, version, kind, `match`) with a refusing `NullFaceMatcher` and a labelled `EmulatedFaceMatcher`, measured false-accept reporting, and one clock (the service's) for every timestamp a decision produces. `api/superadmin/step_up.py` (new): `/step-up/status` (what would refuse you, before you try), `/challenge`, `/{id}/verify`, `/enrol`, `/attempts/{id}`, `/emulation/measurement`. `api/superadmin/trading_interventions.py`: `ExecutionRequest` takes an approval **or** a bound proof; a proof is spent against the parameters derived from the ledger (never the caller's), an invalid proof is refused by name in every mode, `enforce` refuses an approval alone, `off` refuses a presented proof, and the executing event + response record `authorization_basis`. `auth/service.py`: `AuthService.verify_totp_for_user` reuses the login path's decryption and verifier; `auth/router.py`: `get_auth_service()`. `docs/audit/STEP_UP_AUTHORIZATION.md` (new): the operator runbook. | `tests/unit/test_step_up_authorization_is_bound_per_action.py` — **49 tests**, including the assembled-app reachability control (401/403 from the auth dependency on `/api/superadmin/step-up/*` and its `/api/v1/` alias, control: unclaimed path → 404/405) and the derivation-pairing test that pins the challenge's hashes against the hashes the execute route recomputes; **30 injected defects in a disposable worktree → 30 failures, `bad: 0`** (`audit-2026-10/inject_step_up_defects.py`, evidence `audit-2026-10/design/step-up-injected-defects.json`); ruff clean; `docs/API_ENDPOINTS.md` regenerated (+6 rows). One defect was found by the controls before the injector ran (two clocks: the service's injected clock and the store's wall clock meant the expiry test tested nothing) and one by the seam (a pluggable verifier returning an unnamed reason produced a nameless refusal) — both fixed, with controls. | **FIXED** |
| F-33 (part) | `auth/service.py`: `revocation_store_status()` — the honest probe (live round trip on a bounded refresh interval, raises nothing, reports the consequence in words). `api/health.py`: a new **`token_revocation` component, critical in every environment**, because the bearer dependency fails closed and refuses *every* authenticated request while the store is unanswerable; `redis`'s `critical` flag fixed to describe the deployment in both branches (it used to depend on whether the check succeeded). `auth/service.AUTH_STORE_UNAVAILABLE_DETAIL` is now the one 503 message, shared by all five call sites, and `auth/router.py`'s login handler names the store only when the store is the cause. | `tests/unit/test_readiness_follows_the_auth_store.py` — **10 controls**, including the invariant that the refused state and the readiness state are the same state and one that fails if the probe stops asking the store; `audit-2026-10/inject_f33_defects.py` — **7 injected, 7 caught, 0 survived** (`audit-2026-10/design/f33-injected-defects.json`), the last being the revocation check **failing open** (accepting a token whose revocation status is unknown — a security hole, not a usability one). **Live:** `audit-2026-10/f33_live_check.py` against two running instances; store down → readiness **503** with `token_revocation` in `failed_critical` **while `redis` still reports healthy**, login **200**, `/auth/me` **503** naming the store; store up → readiness **200** and `/auth/me` **200** (`audit-2026-10/design/f33-readiness-live.json`; emulated Redis stand-in labelled). | **PART-FIXED** — readiness/message/probe half **and** the storage half (2026-10-13: `auth/service._TokenBlacklist` now opens the deployment's `REDIS_URL` through the shared `inject_redis_password`, honours its host/port/TLS/database, redacts the address it logs, and **fails closed** on a URL that is set but unusable instead of silently opening another server; 8 controls in `test_the_revocation_store_uses_the_deployments_redis.py`, `inject_f33_defects.py` now **12 injected · 12 caught · 0 survived**, live pair re-run and **passing** — `design/f33-readiness-live.json` + `design/f33-store-live-evidence.json`). The remaining config half (**55** `getenv("REDIS_URL")` call sites in 42 files; 54/42 before this repair) is open and named in F-33 |
| F-81 the WS broadcasters were never stopped (2026-10-13) | `api/ws_live.py`: `stop_broadcasters(timeout=…)` (cancel the tasks on the running loop, wait a bounded `WS_BROADCASTER_STOP_TIMEOUT_S` = 5 s, return the names of anything still running) and a `_broadcasters_stopping` flag that suppresses the restart policy from the moment shutdown starts (`start_broadcasters()` clears it, so a second lifespan in the same process still starts them). `app.py` `shutdown_event()` calls it first, before the background-task sweep. | `tests/unit/test_the_broadcasters_stop_when_the_app_stops.py` — **7 controls**: a started broadcaster stops and `stop_broadcasters` does not return before its tasks finish; a broadcaster that genuinely refuses to stop (`uncancel()`) is **named** as a straggler inside the deadline; stopping before starting is not an error; a broadcaster that dies during shutdown is not restarted; the restart policy still works **outside** shutdown (so the repair cannot be "delete the restart branch"); starting again clears the flag and really starts again; and the assembled application, booted through its real lifespan, leaves nothing running when the context exits — which fails the moment the call is removed from `app.py`. **Measured effect:** a 10-test module in a fresh injection worktree went from **119.97 s of teardown** (`--durations`, three `api/ws_live.py` tasks named by a faulthandler dump, `signal_broadcaster` with `cancelling() == 0` because it had already been restarted) to no teardown above 0.2 s; F-33's deliberate-defect round in that worktree went from *baseline not green* to **7 injected · 7 caught · 0 survived in 78 s** with the emulated Redis stand-in reachable — the condition that reproduced the hang. | **FIXED** |
| F-82 the default rate limit metered static files (2026-10-13) | `core/middleware.py`: `_RL_EXEMPT_SUFFIXES` + `_is_static_asset(path)` (a file-type rule: outside `/api/` and `/ws`, lowercase suffix in a known static set) consulted by `DefaultRateLimitMiddleware.dispatch()`. The exemption list's own comment carries the cost measurement (ten frame images on one review page; the SPA's chunks, stylesheets and fonts on every page load) and the counter-argument that keeps it narrow (`.csv`, `.zip` and anything unknown stay metered; an API route that generates a PNG stays metered). | `tests/unit/test_the_rate_limit_meters_work_not_bytes.py` — **6 controls** on the real middleware with a stubbed allowance: the budget really is spent (429 with `per minute` in the detail), a static asset is served after the budget is gone **and does not even consult the limiter** (asserted by call count, not by status), an asset-shaped path inside `/api/` stays metered, a document route stays metered, the rule is case-insensitive, and unknown suffixes are metered. `audit-2026-10/inject_rate_limit_defects.py` → **4 injected · 4 caught · 0 survived · bad 0** (`audit-2026-10/design/rate-limit-injected-defects.json`). **Why it mattered:** the audit had recorded the 429s against the *login* flow as a testing note and run its browser checks with the default limit disabled; the limit is Redis-backed and per caller, so the operator shares that budget with their own browsing. | **FIXED** |
| F-83 every shutdown logged a trading-engine stop error that never happened (2026-10-13) | `hopefx_engine.py`: `_brain_stats()` (reads `stats` only when the injected brain actually has a dict there) + `_brain_counter(name)` (returns only a real integer — a missing counter is `None`, never `0`, and a boolean is not a count) + `_get_status()` asking for `recent_decisions` when the brain has it and falling back to the other class's `decision_history` when it does not + `stop()` reporting `signals=<n>` or `signals=not measured (…)`. | `tests/unit/test_the_engine_reports_a_brain_it_cannot_count.py` — **8 controls**, including `stop()` exercised for real in both brain shapes (the failure was in its last line, so the assertion is that a successful stop is never logged as an error and that the count is printed when it exists). `audit-2026-10/inject_f83_defects.py` → **4 injected · 4 caught · 0 survived · bad 0** (`audit-2026-10/design/f83-injected-defects.json`), the first being the original defect verbatim. **Cause:** two classes are named `HOPEFXBrain` (`brain/brain.py`, `brain/hopefx_brain.py`) and only one exposes `stats`; the engine is handed whichever the factory injected. **Open:** the two classes are not merged — both are used, and collapsing them is a separate change. | **FIXED** |
| F-84 the biometric authorization could not be used from the platform (2026-10-13) | `frontend/src/pages/StepUpAuthorization.tsx` (new): the operator's side of the step-up mechanism, in the order it runs — the deployment policy before the attempt (mode with its three meanings, matcher and kind, factors, liveness floor, this account's enrolment, and the backend's own `would_refuse_with`); enrolment from the camera (refused by name where no matcher is configured, never offered as a dead button); a challenge bound to one named operation (`intervention_id` sent when there is one, so the parameters are derived from the ledger the executing route re-derives from); frames plus the account's TOTP; the single-use proof reference with its binding and `matcher_kind`; the per-attempt ledger rendering every factor, outcome and reason; and the intervention queue with `Execute with proof` (`step_up_proof`, so the proof can actually be spent). Wired at `/step-up` behind the superadmin guard, listed on the Operations hub and described in `navDescriptions.ts`. `<App>.tsx`/`navConfig.ts` unchanged in behaviour apart from the new entry. | `frontend/src/test/step_up_authorization_page.test.tsx` — **19 controls**, including: an unreachable policy renders an outage and never the flow (every fact in it would be invented); the emulated matcher is labelled where it appears; the browser-side emulated frame source is offered **only** when the deployment enabled it, and with it disabled a camera-less host is refused rather than substituted; a refusal names **each** failed check; an unread ledger is unread, never zero attempts; the execute call carries `step_up_proof` and the approved row only. Four more, each one a defect the *live* flow found that the mocked boundary could not: a request-level refusal says **no check ran: the request itself was rejected** instead of claiming *0 check(s) failed*; the request button is closed until the operation is bound (an intervention id, or the parameters *and* the scope the digest covers) with the reason shown; the scope is sent on the free-form path; and a ledger whose `proof` is `null` — the route's real answer — renders as no proof rather than throwing inside the card and unmounting the page (`'proof_id' in null`). `audit-2026-10/inject_f84_defects.py` → **11 injected · 11 caught · 0 survived · bad 0** (`audit-2026-10/design/f84-injected-defects.json`). **Measured consequence:** the reachability instrument (F-79) moved `called from the front end` 326 → **328** and `unreferenced` 181 → **177**; the extra route was the prefix false positive MC-16 records. **End-to-end, in the running platform:** `audit-2026-10/browser/step-up-page-render.mjs` signs in as the superadmin (answering the account's own TOTP code), opens `/step-up`, enrols, asks for a challenge bound to a named operation, captures frames, submits a **wrong** second factor, reads the refusal and the ledger it wrote, then asks again and mints a proof — **22/22 checks, a proof minted live** (`audit-2026-10/design/f84-browser-end-to-end.json`; every proof is labelled emulated, because the deployment under test runs the emulated matcher). | **FIXED** **Spend path proven live 2026-10-13** (`audit-2026-10/f84_live_dual_control.py`, new): with a second superadmin for dual control, a challenge is issued for one intervention, every factor runs, a proof is minted, a *different* operator approves, and the proof is spent through the intervention route — **17/17 checks**, evidence `design/f84-live-dual-control.json`, every proof labelled emulated. The run also proves the controls that must answer later: a spent proof cannot be spent again (409), a proof minted for one intervention cannot authorize another or be presented by another operator (403 `step_up_proof_not_valid`), an execute with no authorization is refused by name (403 `authorization_missing`), the ledger records `authorization_basis: step_up_proof` for the attempt it authorized, and the attempt ledger keeps `liveness`, `face` and `second_factor` as separate rows rather than one verdict. Nothing was traded: authorization passed and the deployment's own gate refused (404 `position_not_found`; `book_unreadable` when the paper account lease is held, measured at 1 in 4 runs during the Redis swap and 0 in 3 runs after — the check is two-sided, so an authorization refusal can never satisfy it). Re-verified from a recycled sandbox along with the browser pass (**22/22**, proof minted) after F-88/F-89 made the deployment state rebuildable. |
| F-86 a refreshed superadmin token lost its second-factor claim (2026-10-13) | `database/user_models.py`: `UserSession.two_factor_verified` (non-nullable, `server_default` false — every older row fails closed). `auth/service.py`: `login` records `_totp_verified` on the session it opens; `_create_refresh_session(..., two_factor_verified=False)` writes it, defaulted so a caller that has not thought about the question cannot claim a factor it never proved; `refresh` reads it off the session being rotated, carries it onto the rotated token **and** the new session row, and demotes it when the account has since turned the factor off. `alembic/versions/b0c9d8e7f6a5_record_session_second_factor_evidence.py` (guarded per column, like its siblings, because a `create_all()` deployment already has the column). **Rejected:** `bool(user.totp_enabled)` — it reads the account's current setting where the evidence is what *this session* proved. | `tests/unit/test_a_refreshed_token_keeps_its_second_factor_claim.py` — **8 controls**: the claim survives a rotation and a second rotation; a login with no second factor never gains it by refreshing; a session row that never proved the factor is not promoted (the control that fails the cheap derivation); disabling the factor demotes the next rotation; the session records the evidence, and records its absence. `audit-2026-10/inject_f86_defects.py` → **4 injected · 4 caught · 0 survived · bad 0** (`audit-2026-10/design/f86-injected-defects.json`). **Measured live:** login → refresh → second rotation all carry `two_factor_verified: true` and `GET /api/superadmin/step-up/status` answers **200** on each (was **403** on the first rotated token). | **FIXED** |
| F-87 a challenge with no scope crashed the route instead of being refused (2026-10-13) | `api/superadmin/step_up.py`: `create_challenge` requires the scope when no `intervention_id` supplies one from the ledger and refuses it by name at **400** — the shape of the parameters check beside it — instead of reaching `authorization_binding_hash`, which cannot accept an empty scope because the scope is one of the four fields in the digest. `frontend/src/pages/StepUpAuthorization.tsx`: the request button is gated on the scope, the reason is shown, and the field is labelled for whether it is required or derived. Found by driving the F-84 page end-to-end: `POST …/step-up/challenge` with parameters and no scope answered **500** `{"error":"Internal server error"}`, traceback ending `ValueError: scope is required`. | `tests/unit/test_step_up_authorization_is_bound_per_action.py` — **3 controls**: no scope → 400 naming `scope is required`, never a 500; a whitespace-only scope is refused the same way; and with a scope the challenge is issued and its `binding_hash` equals the digest the executors recompute. Injection 31 of `audit-2026-10/inject_step_up_defects.py` (which also stopped scoring an injected `ERROR` as SURVIVED — MC-17) → **31 injected · 31 caught · 0 survived · bad 0** (`audit-2026-10/design/step-up-injected-defects.json`). | **FIXED** |
| F-88 the emulated Redis refused the deployment's own password (2026-10-13) | `audit-2026-10/redis_protocol_standin.py`: `--requirepass` (default `$REDIS_PASSWORD`) enforced through fakeredis' own `requirepass` config, with the divergence stated in the docstring; `build_server()` and `build_parser()` split out so the credential behaviour is testable on a private port; `tests/unit/test_the_emulated_redis_takes_the_deployments_password.py` (new, 6 controls); `audit-2026-10/inject_redis_standin_defects.py` (new, 3 injected → 3 caught, `design/redis-standin-injected-defects.json`) | **LANDED** | Found by running this register's own bootstrap recipe from nothing after the sandbox recycle. A generated `.env` carries a random `REDIS_PASSWORD`; the stand-in served without one, so `AUTH <that password>` answered `WRONGPASS` and the platform reported the revocation store as unreachable — `POST /api/v1/auth/2fa/setup` → **503**, EventBus local fallback, kill-switch latch check failing, data-layer cache disabled. Every one of those is correct behaviour under an outage, and none of them was witnessing an outage: the emulation could not accept the credentials the deployment holds, which makes a fail-closed control indistinguishable from a broken one. MC-18 records the limit that remains (fakeredis serves clients that never authenticate; a real `redis-server` does not), and the loopback-only guard is asserted unchanged. |
| F-89 a lost second factor had no recovery path (2026-10-13) | `scripts/create_superadmin.py`: `--clear-2fa [--force] [--reason]` and `_clear_second_factor()`, which clears the enrolment, leaves the password hash and role alone, refuses `production`/`staging`/unset `APP_ENV` without `--force`, reports a no-op as "nothing to clear", and appends a `CRITICAL` `second_factor.cleared` entry to the tamper-evident `audit_log` chain; `tests/unit/test_a_lost_second_factor_can_be_cleared.py` (new, 12 controls, run as processes against a temporary SQLite database); `audit-2026-10/inject_second_factor_recovery_defects.py` (new, 5 injected → 5 caught, `design/second-factor-recovery-injected-defects.json`); `audit-2026-10/enrol_operator_2fa.py` (new): recovers an enrolled operator's secret from the database, re-enrols through the account's own `/auth/2fa/setup` + `/confirm` only when it cannot, and says which happened; `audit-2026-10/bootstrap.sh`: new `--env` and `--serve` sections plus the chromium-libs and browser-recipe steps | **LANDED** | The 2026-10-13 recycle regenerated `CONFIG_ENCRYPTION_KEY`, so the enrolled `User.totp_secret` became undecryptable and the account's three routes back composed into a deadlock: login is **401 "2FA code required"** once enrolled, `/2fa/setup` wants a session, `/2fa/disable` wants a code from the factor that is gone — and the audit's own superadmin was locked out of the deployment it audits, with a hand-edited database row as the only procedure. The recovery is deliberately awkward (never implied by `--reset`, fails closed outside development, clears but never enrols, and audits itself) because it removes a control by design. With `--env`/`--serve`, the entire deployment the evidence depends on — `.env`, schema, seeded users, two superadmins for dual control, both second factors, the password-matched emulated Redis and the server — rebuilds in two commands, and both F-84 runs were re-taken from nothing (17/17 and 22/22). |
| F-90 the map and location surface could not be operated from the platform (2026-10-14) | `frontend/src/pages/Geospatial.tsx` (new, 711 lines): seven panels in the order the questions are asked — Positions (a coordinate grid that states it is not a basemap), Layers (state, attribution terms, cost per 1k, the budget check), Imagery catalogue (archive query and the *ask for it as live* refusal), Places, Shares, Watches — plus the four leading measurements and the store statement every payload carries. `hooks/useApi.ts`: typed `geospatialApi` (12 methods) added above `devicesApi`. Wired at `/geospatial` behind the superadmin guard, listed on the Operations hub and described in `navDescriptions.ts`. `audit-2026-10/browser/geospatial-render.mjs` (new): the browser pass. `audit-2026-10/inject_geospatial_page_defects.py` (new): the page's own deliberate-defect round. | `frontend/src/test/geospatial_surface_shows_and_refuses.test.tsx` — **10 controls**: an empty registry says "no devices are enrolled" rather than drawing an empty map; the grid signs itself as a coordinate grid and not a basemap; an unmeasured device is never given a coordinate; a recorded fix carries its source, and an emulated one is marked; a refused share is shown as the refusal, with the backend's message; an imagery refusal is a state with its code, never an empty result; an unknown cost prints *not measured* and names the unpriced layers; a layer's reason and missing attribution are stated rather than invented; the store statement is carried; a watch is not offered without a recorded position to centre it. **Browser, live:** 16/16, including the refusal on screen verbatim (`bbox_out_of_range`) and *the refusal is not dressed as an empty result*. **Injection:** 7 injected · 7 caught · 0 survived · bad 0 (`design/geospatial-page-injected-defects.json`) — four of them only the live harness could catch, and the round rebuilds the served bundle from the restored sources afterwards. **Reachability (F-79):** write routes 519 → **526**, called 328 → **335**, unreferenced **177 → 177**. | **LANDED** |
| F-91 the audit's browser harnesses could not sign in once the operator had a second factor (2026-10-14) | `audit-2026-10/browser/totp.mjs` (new): RFC 6238 with no dependency, cross-checked against `pyotp` at three instants. `audit-2026-10/browser/login.mjs` (new): the shared sign-in, returning `supplied` / `not-asked` / **`no-secret`**, the last of which fails the run instead of measuring a session nobody has. Both harnesses (`audit-progress-render.mjs`, `geospatial-render.mjs`) now record every response ≥ 400, **name them**, and fail only on the ones they did not cause; JavaScript exceptions are their own check. | Reproduced against the running deployment: the seeded superadmin's enrolment (the point of F-89) makes a password-only login answer 401, and `audit-progress-render.mjs` — whose 19/19 is this register's browser evidence for the review surfaces — stopped at the login screen, reporting it as four content checks failing on a page never reached. The console filter could not distinguish the login's own expected 401 from a fault, so the harness would have failed on a healthy deployment either way. **After the repair:** `audit-progress-render.mjs` **21/21** (the one non-2xx is its own login 401, named), `geospatial-render.mjs` **16/16**, no JavaScript exception in either. | **FIXED** |
| F-92 the restored WP-12 prototype had no registry entry, so the docs gate was red (2026-10-14) | `docs/REGISTRY.toml`: the entry for `docs/audit/prototypes/WP-12-alert-to-incident/README.md` (tier T3, owner, `state = "active"`, note naming the restore commit `b0f51ac` and why the omission is a finding). | `b0f51ac` restored the prototype directory that `cae8d95` had deleted against the do-not-delete rule — correctly — but did not register the README, and a document on disk with no registry entry is a **blocking** finding by this repository's own rule. `tests/unit/test_docs_registry.py` had been failing since that commit and no step in the fix sequence ran it; found by running the gate. **After the fix:** 21 passed; `doc_metrics.py --check` 13 · 39 · 0; `docs_freshness.py` 0 blocking, 0 baselined. The gate is in `bootstrap.sh`'s verification block. | **FIXED** |
| F-93 an advanced order was reported as submitted while nothing held it (2026-10-14) | `execution/advanced_orders.py`: `AdvancedOrderRefused` (a named refusal), `AdvancedOrderManager.custody()` (`held_by` broker/platform/none + `monitoring` + statement), `_require_a_custodian()` called before every order is constructed, `native_error` recorded on the order when a native submission fails, `custody` and `native_error` on all three order types' `to_dict()`, and `get_advanced_order_manager()` resolving the instance the application started instead of a singleton nobody started. `api/advanced_orders.py`: `_submitted()` renders the reply with custody and any native error, `_refused()` answers **409 `no_custodian`** rather than a 500, and the active list carries the deployment's live verdict. | `tests/unit/test_advanced_orders_report_custody.py` — **9 controls**, three driving the real router through the ASGI stack. `audit-2026-10/inject_f93_defects.py` → **8 injected · 8 caught · 0 survived · bad 0** (`design/f93-injected-defects.json`), last injection = the original defect verbatim, worktree bytes verified back. Two existing suites (`test_advanced_orders_are_owner_scoped.py`, `test_execution_advanced_orders.py`) now start the manager, because submitting into an unmonitored one is the defect. **Not claimed:** platform custody is in-memory — it does not survive a restart (F-52's gap), and no live broker is configured here, so `broker` custody is asserted against a fake that advertises native support. | **FIXED** |
| F-94 33 `var(--…)` call sites named a design token declared nowhere (2026-10-14) | `--fs-sm` ×23, `--fs-caption` ×4, `--fs-lg` ×2, `--on-accent` ×3, `--surface-raised` ×1 — no fallback means the declaration is invalid at computed-value time, so 29 sizes never set a size and three accent-filled controls (`Dashboard`, `Observability`, `Transparency`) painted the inherited `--text` on the accent at **1.83:1** (`--accent-ink` is 8.45:1); the selected density option was distinguished by border colour alone. Fixed site by site with the intended role, and — the half that matters — `frontend/src/test/design_tokens.test.ts` now checks every caller in `src/**/*.{ts,tsx,css}`, not only `index.css`, ignoring stated fallbacks and runtime-built names. | `audit-2026-10/inject_type_token_defects.py` → **6 injected · 4 caught · 2 stayed green as designed · 0 survived** (`design/type-token-injected-defects.json`), each restored by hash. 25 of the 33 were in `pages/Geospatial.tsx`, committed in `1721602`. | **FIXED** |
| WP-12 (backend) | `api/superadmin/alerting.py`: `_read_alert_history()` reads the fired-alert store and returns `(entries, unavailable_reason)` instead of an empty list either way; new `GET /alerting/fired/{event_id}` (the incident, its rule, its scope, and a named `unstated` list) and `GET /alerting/rules/{rule_id}/incidents` (the return trip); the list gains `severity`/`rule_id`/`limit`, `scope`, `availability`/`measurement_status`/`unavailable_reason`, and `total` that counts what it returned against `total_unfiltered`; `test_alert_rule` reports `history_recorded`/`history_note` instead of a bare `ok`; `_append_alert_history` returns whether it wrote. `cache/redis_client.py`: `is_redis_substitute(client)` (additive — the fallback stays, 33 modules and 18 test files depend on it). `docs/API_ENDPOINTS.md` regenerated (+4 rows, 0 removed; also fills two description cells that were blank). | **31 tests** in `tests/unit/test_an_incident_is_not_an_empty_store.py`; **injected defect** — the substitute guard removed from the reader → **5 failed / 26 passed**, restored and verified with `sha256sum -c` → **31 passed**. **Live, real Redis:** test fire `history_recorded: true`; `GET /fired/{id}` → **200** with `rule_state: found`, `rule_fire_count` 2 agreeing with the rule's own row; the reverse link returns the same 2 and `fire_count_disagrees_with_history: false`; filters narrow `total` while `total_unfiltered` stays 1. **Live, dead Redis** (`REDIS_URL=redis://127.0.0.1:6399/0`, a second instance): list → `availability: unavailable`, `reason: redis_substitute_not_connected`, `total_unfiltered: null`; incident → **503** *"this is not a claim that it is absent"*; test fire → `history_recorded: false` with the reason — before the fix this run answered `measured`/`0`/**404**, which is F-50. **Regression:** the 39-file selection → **1 035 passed / 3 skipped / 1 xfailed / 0 failed** (the two endpoint-doc failures present in the earlier batch runs are gone; their HEAD-side cause is MC-13). `doc_metrics --check` → 0 drifted; `api_documentation_generator.py --check` → up to date. | **LANDED** (backend) · UI half NEEDS-DESIGN-APPROVAL |
| WP-13 | `core/middleware.py`: `_with_v1_aliases()` + `_STARTUP_GATE_ALLOW_EFFECTIVE`; `dispatch` matches the derived tuple. New `tests/unit/test_the_startup_gate_serves_both_forms_of_a_namespace.py`. | **Live, both states, same second.** Before: `/api/superadmin/alerting/rules` **200** vs `/api/v1/superadmin/alerting/rules` **503** start-up. After: `/api/v1/superadmin/alerting/rules` **401** (reached its route) *while* `/api/v1/trading/positions` **503** and `/api/trading/positions` **503** — the gate provably active, so the allow-list and not completed warm-up is what served it. **10 tests**, with the injected control (list reset to the original tuple → v1 back to 503). **A trap found in the test itself:** the first draft asserted a gated path was 503 and got 200, because `tests/conftest.py:25` sets `STARTUP_GATE=false` for the whole unit suite — the middleware was returning early and every assertion about it was vacuous; the fixture now forces it on. | **LANDED** |
| WP-13b (F-50 root remedy) | `cache/redis_client.py`: `_may_substitute_redis()` + the refusal branch in `get_sync_redis()`; `api/superadmin/alerting.py`: `redis_unreachable` distinguished from `redis_not_configured`. New `tests/unit/test_an_unreachable_redis_is_not_replaced_outside_development.py`. | Outside `development`/`dev`/`test` an unreachable Redis now returns **`None`** instead of an empty in-process fakeredis, logged CRITICAL and recorded as `connect_failed`. **16 tests**; **injected defect** — refusal removed → **8 failed / 8 passed**, restored and verified with `sha256sum -c` → 16 passed (and the WP-12 suite still passes under that injection, which is the two layers showing). **Blast-radius measurement:** 108/108 sync-client call sites guard `None`. **Regression:** the 11 files that pin fakeredis → **239 passed**; the 39-file selection → **1 035 passed / 0 failed**. Two pre-existing red sets measured against HEAD rather than assumed: `tests/unit/test_token_revocation_survives_redis.py` **identical 5 failures** both states (see X22), and four files that are order-dependent — **26 failed / 49 passed alone in both states**, and green inside a batch. | **LANDED** |
| WP-09 | `scripts/frontend_artifact.py` (new): derives the built directory from `vite.config.ts`'s `outDir` and the mounted directory from `core/page_routes.py`, then checks every declaration. `scripts/ci/gate_frontend_artifact.py` (new gate). Corrected: `app.py` `CANONICAL_FRONTEND_ARTIFACT` → `"static"` (it published `"frontend/dist"`), `frontend/production-artifact.json` `build_output` → `"static/"`, `deployments/docker/Dockerfile` `COPY --from=frontend-builder … /static /app/static` (it named `/frontend/dist`). Reworked: `deployments/verify_frontend_surfaces.py` no longer asserts the literals that required the defect; `tests/unit/test_frontend_canonical_artifact.py` compares against the derived value; `tests/unit/test_one_declaration_of_the_frontend_artifact.py` (new, 18 tests). | **Measured before changing anything:** `cd frontend && npm run build` → `✓ built in 4.74s`, PWA v1.3.0, 98 precache entries, **97 files in `static/`**; `frontend/dist` does not exist before or after. **The check can fail:** 18/18 new tests, one injection per declaration, and the two that prove the check is derived rather than two constants compared — moving the Vite `outDir` moves what is expected, and moving the mount does too. **The guard that could not fail now does:** restored to the F-32 state it used to enforce, `check_repository` reports 3 errors where it previously reported PASS. **The pre-existing test that pinned the fiction** (`test_frontend_canonical_artifact.py`) is green with a derived assertion. `python scripts/frontend_artifact.py --require-build-output` → PASS against the real build on disk. **Adding a gate has three consequences, all followed through:** `docs/GATE_EVIDENCE.toml` gained a row for the new gate with the node that demonstrates it returning non-zero (`TestTheGateItselfCanFail::test_the_gate_exits_nonzero_on_the_original_deployment_defect`, which runs the gate as a subprocess against a fixture restored to the F-32 state). The ledger's baseline already held `unproven_count = 0`, so the new gate had to ship that evidence to keep the ledger at **42 gates · 42 proven · 0 unproven** instead of 41/42/1 — and `scripts/gate_evidence.py --check` confirms it (`docs/GATE_EVIDENCE.toml` diff: **7 lines added, 0 removed**, after an initial `--generate` rewrote the whole file reordered and was thrown away — a 770-line diff is not a reviewable way to add one row). And `doc_metrics` caught that `docs/ai/MASTER_OUTSTANDING.md` states the gate total in six places, all now **42**. `doc_metrics --check` → **0 drifted**. | **LANDED** |
| Operative layer (2026-10-13, the owner's "be operative") | `devices/execution.py` (new): `Executor` protocol, `FunctionExecutor`, `RefusingExecutor`, `JobRunnerExecutor`, `Actuator`, `OperationLedger`. `devices/catalog_defaults.py`: `hopefx.job_runner` as a `SERVICE_VERIFIED` class whose job-type allowlist is read from `RunnerJobRequest.model_fields`. `devices/manifest.py`: `SERVICE_VERIFIED` at rank 2 (hardware stays 3) with its version proof. `devices/dispatch.py`: `NO_EXECUTOR`/`APPROVAL_REQUIRED` land *before* the send; `capability_reasons` so a capability refusal reports the cause and not only the classification. `api/devices.py` (new): 8 routes; `ai/policy/roles.py` rows (reading = admin, acting = superadmin+2FA); registered in `core/router_registry.register_routers`. `frontend/src/pages/superadmin/DevicesSection.tsx` (new) + a `devices` tab, `devicesApi` helpers. | 32 + 27 + 5 backend tests, 9 + 3 frontend tests. **Five injected defects, all detected, tree verified byte-identical (sha256):** completing without an observation (M1), removing the approval pre-flight (M2), downgrading the acting endpoint's auth to admin (M3), unregistering the router so the route is shadowed by the SPA catch-all (M4), restoring the hand-written extension list (M5). **Route reachability asserted over HTTP through the assembled app** (401 from the auth dependency, with the catch-all's 404 as the control), because this repository has twice recorded a router that resolved and was unreachable. **A real bug found by the tests:** a zero poll interval made the status poller spin forever — the loop is now bounded by count as well as by time. Also: the poller returns `unknown`, never `failed`, for a job still running at its deadline. Commit `d92e47b`, pushed. | **LANDED** |
| Four owner-reported defects (2026-10-13) | (1) `hub/VizMarks.tsx`: a rejected `play()` is displayed by name with a remedy — an autoplay refusal fires **no** `error` event, so the rejection was the only signal and it was being swallowed. (2) `hub/mediaSource.ts`: `EXTENSION_KINDS` is the single source; the parser and `MEDIA_EXTENSIONS` both derive from it (ico/ogg/mkv were parsable and unadvertised). (3) `devices/location.py`: `(0,0)` is **accepted** as a real coordinate; absence is `None` with `no_coordinates_supplied`, and missing ≠ out-of-range is asserted as two different facts. (4) `devices/maplayers.py`: four cost states; an incomplete or unmeasured projection is `None`, never `0.0` and never a partial total labelled "estimated". | 5 new location/map regression tests; 3 new frontend media tests (30/30 in that file); 7 new panel tests. **A correction about my own work:** the earlier claim that defect 1 was fixed was **false** — the first attempt landed the remedy table and the render but not the state or the catch, and the file threw `ReferenceError: playRefusal is not defined` on render (19 of 30 tests failed). The fix is claimed only after running it. Commit `d92e47b`, pushed. | **LANDED** |
| Repairs found while verifying (2026-10-13) | `gate_package_ownership`: `devices/` registered with `forbidden_importers = [brokers, execution, risk, strategies, backtesting]`; `persistence/` and `migrations/` registered as measured (F-53); `api`/`tests` allowed to import `devices`. `frontend_emoji_ratchet`: the hub's transport glyphs are Lucide SVGs. `frontend_size_ratchet`: eight numeric spacing utilities in four pages → the repository's own `px-chip-x`/`py-chip-y`/`mr-s1` tokens; count back to the 1 275 baseline. `test_one_declaration_of_the_frontend_artifact`: the build output was rebuilt from source. `audit-2026-10/bootstrap.sh`: the import check demanded `jose`, which this repository deliberately no longer installs (`tests/unit/test_jwt_pyjwt.py` asserts `from jose` is absent), so a correct environment failed the check and the script stopped before `npm ci`; it now checks `jwt`/`joserfc` and completes end to end. | All four controls now exit 0, each verified red at `2c44b25` in a **pristine worktree** before the repair. `gate_evidence.py --check` 42/42/0 with `note` fields recording each repair; `doc_metrics --check` 0 drifted; `docs_freshness` 0 blocking. Commits `d92e47b`, `3480e16`. | **LANDED** |
| The undefined-name class, swept (2026-10-13) | `ai/jobs/runner.py`: `import os` (the job runner's capacity control could not run at all). `ai/memory/tiers.py`: `remember()` gains the `tenant_id`/`scope`/`version` parameters its body already referenced and validated, records them on the entry with the defaults the module's own reader already fell back to, and stores `content_digest(value)`; one `MEMORY_ENTRY_VERSION` declaration shared by writer and reader. `brokers/oanda_paper_clock.py`: the "do not overwrite a running stamp" branch reads the masked account from the stamp, the unverified-stamp branch now discards the discarded stamp's start time as well (it could open the live gate on the day a seed file was written), and the verbatim-duplicated guard is one guard. My own two sites: `Iterable` imported in `devices/execution.py`; `subprocess` imported once in the artifact test. `examples/generate_proof_artifacts.py`: the malformed `noqa` directive replaced by a reason on its own line. New tests: `test_no_module_uses_an_undefined_name.py` (3), `test_a_verified_stamp_is_read_not_guessed.py` (2). | **F-56 as well:** `scripts/capability_callers.py` now searches source files only, because a symbol named in a Markdown document was counting as a production caller — measured over one tree, **0 flagged rows with prose counted, 23 with source only**; `test_capability_screen_triage.py` 11/11 (was 2 failed in every worktree), and three new tests in `test_capability_callers.py` (14/14) that fail on the untouched instrument. **Instrument:** `ruff --select F821` over 2 502 files → **11 findings in 4 files; 0 now**. **54 → 125** in the seven operator-memory suites (47 of the failures were this one root cause). The four job-runner tests: **4 failed → 21 passed**, and a job submitted through `get_runner()` ran to `succeeded` with its result. Capacity measured live: default 4, `8` honoured, `99` and garbage fall back to 4. **Injected-defect evidence:** the new tests copied into `/tmp/pristine` → the sweep fails on the 11 findings, both clock tests fail on the `NameError`, and the repository's own provenance test fails with it. | **LANDED** |
| F-49 — the trade journal (2026-10-13) | `alembic/versions/a9b8c7d6e5f4_*.py` (new) + `database/models.py`: the snapshot columns `symbol, side, entry_price, exit_price, size, pnl, opened_at, closed_at, followed_rules`, all nullable, each guarded so a create-all database is not broken. `api/journal.py`: the trade fields of `JournalEntry` became optional, `_row_to_dict` converts driver datetimes and accepts a row or a mapping, `create_entry` stores the whole snapshot and answers **404** for an unknown `trade_id` (was `IntegrityError`-as-500), `update_entry` persists the four fields it declared and silently dropped, `get_stats` answers **503** for an unreadable store instead of a measured zero. `frontend/src/pages/TradeJournal.tsx`: every trade field nullable, absence rendered as absence, the deviation badge only on an explicit `false`, the re-trade button requires a symbol, the Inspect link requires an id. New tests: `tests/unit/test_the_journal_can_store_and_return_an_entry.py` (8), `frontend/src/test/journal_absence_is_not_a_zero.test.tsx` (5). | **The strict `xfail` is gone** — as designed it turned into a failure the moment the mapping was repaired, forcing the marker off — and `test_record_routes_resolve.py::test_the_journal_can_return_a_row_it_has_stored` passes (Redis protocol served over TCP by fakeredis in this sandbox, labelled). The 8 tests run against a real SQLite database built by `create_all()`: a note round-trips with its absences absent, a snapshot round-trips, the `symbol` filter reads a column that exists, PATCH persists all four declared fields, an unknown trade is 404, a malformed timestamp 422, an unreadable store 503, a readable empty store a real zero — and one of them is the second break behind the first, the driver's `datetime`s against a model that declares strings. **The repository's own control caught my mistake:** the revision id I first chose was already taken, and `test_migrations_run_over_a_create_all_database.py` failed with `CycleDetected` until it was renamed, then 4/4. **Injected defect (display half):** the three render defects re-injected into a disposable copy of the page fail exactly the three tests written for them (3 failed / 2 passed, the two positive controls green in both states), then the file was restored and verified by `sha256sum -c`. `tsc` clean; all six frontend ratchets and `gate_frontend_artifact` pass. | **LANDED** (the ledger writer is F-49's remaining bullet in §6) |
| F-58 — the state store follows the event loop (2026-10-13) | `execution/redis_state.py`: `client_factory` + `_client_for_running_loop()` (re-derives per running loop, reuses within one, keeps and logs the old client if the factory raises), `_r` becomes a property, `create_state_store(...)`. `core/startup_factories.py::init_position_manager` wires `aioredis.from_url(..., decode_responses=False)`. `tests/conftest.py`: autouse `_clear_the_order_intent_journal` clears the journal **before and after** each test (the session sweeper never covered it). New tests: `tests/unit/test_the_state_store_follows_the_event_loop.py` (3). | 3 passed here / 2 failed at `2c44b25`. Ordered repro `pytest audit-2026-10/loop_probe_first.py tests/unit/test_crash_recovery.py`: 7 failed / 13 passed → **20 passed ×2** with the probe now in the tree at `audit-2026-10/loop_probe_first.py` (it was `/tmp`-only, and `tests/conftest.py` named that path). | **LANDED** |
| F-59 — a scope-less invocation can be recorded (2026-10-13) | `core/ai_tool_permissions.py`: `NO_ACTIVE_SCOPE = \"<none>\"` + `audit_binding_hash(action, parameters, requester, scope)` — the audit-side binding, same digest, absence as `<none>`, which cannot collide with a real scope; `ai/capabilities/broker.py::invoke_audited_enveloped` calls it. The approval-side guard is untouched. | 10 failures + 1 slice failure (`ValueError: scope is required`) → **51 passed** across the five capability/broker files; `test_tool_authorization_binding.py` still asserts the refusal. | **LANDED** |
| F-65 — "no serving model" reported as "no model" (2026-10-13) | `ml/model_registry.py`: new `declared_identity()` (name, resolved artifact path, entry, state intact) — `active_version()` remains the only serving gate. `api/superadmin/ml_ai.py`: `get_ml_status` quotes the baseline of the record it names, plus `accuracy_baseline_source` and `accuracy_baseline_state`; `list_ml_models` stops reading `registry._load()`. `ml/component_skill.py`: a quarantined record is reported as `not serving (state=…)` with the evidence it lacks, not as "no registered model". `ml/live_inference.py`: tracked bytes are digest-enforced even when nothing serves. | **51 passed** (was 3 failing nodes: `test_incumbent_accuracy_is_not_a_bar`, `test_component_skill_weighting`, `test_model_integrity_load`). Two new controls + six injected defects in a disposable copy, each firing, including the accessor made state-gated (all three contracts fail). | **LANDED** |
| F-66 — a test that passed only while the shipped sidecar was damaged (2026-10-13) | `tests/unit/test_registry_rollback_restores_pointer.py::test_verify_model_passes_on_the_shipped_registry_unchanged`: asserts the committed bundle's real shape — sidecar records a canonical digest, no ledger is committed beside it (named explicitly rather than silently measured), quarantine accepts the identity, live validation refuses and names the missing ledger. | **14 passed** (was 13 passed + this node failing standalone; green in both full-suite runs only because a mid-run artifact write had damaged the sidecar it reads). Four injected defects in a disposable copy, each firing. No production file changed. | **LANDED** |
| F-64 — a live money table sat in neither list (2026-10-13) | `tests/unit/test_money_columns_are_exact.py`: `STILL_FLOAT_TABLES` is a table→reason mapping (13 tables, `trade_journal` included, its reason naming `api/journal.py` as the runtime that must move first). Four new controls: reasons must be real (≥40 chars, no placeholders), the two lists cannot overlap, every listed name must be mapped in this build, and every listed table must still carry a `Float` money column. | **17 passed** (was 1 failing node, in both full-suite runs). Seven injected defects in a disposable copy, each producing its expected failure — including the regression check that the coverage test still fails when a live `Float` table loses its listing. No production file changed; nothing removed from either list. | **LANDED** |
| F-63 — the migration chain is derived, not pinned (2026-10-13) | `tests/unit/test_approval_persistence_migration.py`: `_single_head()` asserts exactly one head (a second head makes `alembic upgrade head` refuse), the approval revision is proven to be *on* the chain, `upgrade head` must land at head, and the downgrade to `b7c8d9e0f1a2` must remove F-49's journal snapshot columns — the only test in the suite that downgrades through those revisions. | 3 passed (was 2 nodes failing in the baseline). Two injected defects in a disposable copy: a second head → all 3 fail; a `downgrade()` that stops dropping its columns → exactly the reversibility test fails. `gate_i_migration_chain` PASSED (41 migrations, one linear chain, head `a9b8c7d6e5f4`). | **LANDED** |
| F-67 — the bus's audit records are classified, and a permitted call that did not run leaves a trace (2026-10-13) | `ai/tools/bus.py`: `record_high_impact_call` / `record_low_impact_call` chosen from the registry's risk instead of a `require_durable=` call-site parameter; the bus ring entry is appended before the durability refusal and marked `dispatch: durable_audit_unavailable`; the exception still raises. `api/safe_agent_platform.py`: `require_durable_audit=False` stated explicitly. | 4 nodes -> 4 passed; 32 passed across `test_audit_caller_inventory.py`, `test_ai_tool_bus.py`, `test_audit_durability_and_truthful_telemetry.py`. | **LANDED** |
| F-68 — the unit suite provides CI's key material (2026-10-13) | `tests/conftest.py`: `setdefault` of `CONFIG_ENCRYPTION_KEY` (CI's value) and `CONFIG_SALT`, beside the existing `APP_ENV` / `SECURITY_JWT_SECRET` / `STARTUP_GATE` defaults. The refusal controls keep working — they `monkeypatch.delenv` the key and still assert `RuntimeError ... refusing plaintext storage`. | 3 nodes failing -> 186 passed across `test_two_factor.py`, `test_qr_secrets_stay_local.py`, `test_auth_service_second_factor_and_lockout.py`, `test_auth_security_repairs.py`, `test_cache_config.py`. | **LANDED** |
| F-69 — a refusal names the gate that refused (2026-10-13) | `tests/unit/test_department_markets_execution.py`: the two assertions name `live_tool_requires_live_mode` and `tool_not_implemented`; the first test gained the approval-absent invocation that produces `human_approval_required`, so its docstring's two independent refusals are now tested. The wrong side was the assertion: `test_tool_authorization_binding.py` and the same file's `test_place_order_is_unimplemented_even_after_exact_bound_approval` pin those codes to those paths. | 2 nodes -> 97 passed across the six files asserting these codes. | **LANDED** |
| F-70 — the document registry covers the file on disk (2026-10-13) | `docs/REGISTRY.toml`: `docs/audit/2026-10-10-cross-repository-integration-gates.md` registered via `scripts/docs_registry.py --generate`, then enriched — owner `hacklove340`, tier `T3`, note naming the evidence boundary. | 1 node -> 21 passed; `--check` `0 blocking, 1 baselined` (196 unowned, the adopted baseline, not increased). | **LANDED** |
| F-57 — the application does not shut down (2026-10-13) | `core/event_bus.py`: the Redis transport is its own generator (`EventBus._subscribe_redis`) with ONE bounded release point in a `finally` (`_release_pubsub`, `_PUBSUB_RELEASE_TIMEOUT_S = 2.0`, never raises) covering normal end, transport error, cancellation and a consumer that stops iterating; the cancellation is re-raised, not converted into a return. | Task dump from inside the hung loop named all three parked tasks (`price_broadcaster`, `signal_broadcaster`, `_eventbus_tick_once`). Same command, same emulated Redis: **before** 51 reconnects in a 32 s run and a teardown killed at the pytest timeout (had reached the 120 s budget); **after** 1 reconnect and **4.94 s** for the whole test. 5 controls in `tests/unit/test_event_bus_subscription_lifecycle.py`; **injected defects:** old cancellation handler → fail in 5.6 s, release removed from the `finally` → fail. | **LANDED** |
| F-48 — one account could read and delete another account's alerts (2026-10-13) | `api/signals.py`: `SignalAlert.user_id`; `create_alert(..., user_id=…)` with the route passing `user.sub`; `get_alerts(symbol=…, user_id=…)` scoped to the caller; new `get_alert(alert_id)`; `DELETE /api/signals/alerts/{id}` resolves ownership first and answers **404** (the same rule `api/alerts.py::_get_owned_alert` follows), and a platform-created alert with `user_id=None` is held out of scoped reads rather than shared into them. | `tests/unit/test_signal_alerts_are_owned.py` **8/8** over the router with two synthetic accounts (another account's list empty; its delete 404 **and the record survives**; engine still triggers, event names the owner). **Four injected defects, four failures** (unscoped list, unscoped delete, unowned shared into scoped reads, creation forgets the owner), one at a time in a disposable worktree. `test_signals_router.py` 13/13 unchanged; ruff clean. | **LANDED** |
| F-76 — the AI Hub's tool surface reported a denial as a success (2026-10-13) | `api/ai_core_actions.py`: a `ToolDenied` is now a 403 carrying the registry's reason codes (it was a 200 with the exception's class name); an allowlisted-but-unregistered tool is its own gate (`tool_not_invokable`, 503, with a remedy) because that is a configuration fault, not a denial; and `GET /api/ai-core/tools` (new) is the catalog — the allowlist with what each call needs, the 48 withheld actions each with its reason, and `disagreements` when the allowlist and the assembled bus disagree. | `tests/unit/test_ai_hub_tool_surface_is_honest.py` **10/10**. **Five injected defects, five failures** (denial as 200; class name as the reason; config fault as a denial; catalog claims everything callable; withheld tools omitted). Read-only is asserted, not assumed: the signature takes no caller arguments, the bus is built `live_mode=False`, and the call passes `approved=False`. | **LANDED** |
| F-75 — the superadmin oversight surface had no authorized action path (2026-10-13) | `api/superadmin/trading_interventions.py` (new) + `persistence/intervention_store.py` (new), router mounted: request → approval by a **different** operator → execution that spends a one-use approval bound to the exact account and position, then reads the book back. `HOPEFX_OPERATOR_INTERVENTIONS` = `off`/unset(paper)/`live`. Every route depends on the single seam `_require_intervention_authority` so the biometric step-up attaches in one place. The read-only `trading_oversight.py` is unchanged and still cannot act. | `tests/unit/test_operator_interventions_are_authorized.py` **21/21**. **Eight injected defects, eight failures** (self-approval; confirmation unchecked; position unbinding; approval unchecked; ack-as-outcome; live gate skipped; restart left in-progress; missing position as success). Two real defects were found in the first draft by these tests: `execute` read its binding fields from the *approval* event instead of the request, and `executing` was not a known ledger state. | **LANDED** |
| F-52 — the operative surface had no persistence (2026-10-13) | `persistence/operative_action_store.py` (new): append-only SQLite journal, one connection per operation, refuses `:memory:`. `devices/action_journal.py` (new): the seam — labelled in-process read cache, observed-write health (`not_configured`/`unknown`/`healthy`/`unhealthy`, literal-`True` acknowledgement), `ActionJournalUnavailable`, and `reconcile_after_restart()` writing in-flight actions back as `unknown`. `devices/dispatch.py`: `Dispatcher(journal=…)`; a **send** requires an acknowledged durable record when a durable journal is installed and refuses with `journal_unavailable`, while post-send outcomes and `send_stop()` are best-effort. `api/devices.py`: `get_runtime()` installs the journal before the dispatcher exists; `GET /api/devices/actions` reports its state and durable count (`null`, never `0`, when unreadable). | `tests/unit/test_operative_actions_are_journalled.py` **10/10`. **Six injected defects, six failures** (send not gated; SENT not journalled; reconciliation disabled; any return treated as an acknowledgement; `:memory:` accepted; API never installs the journal), one at a time in a disposable worktree. 92 tests across the device/operative suites pass; the 36 that the first fail-closed default broke were resolved by putting durability on the production path rather than by weakening the gate. ruff clean. | **LANDED** |
| F-73 — the branch failed its own lint gate (2026-10-13) | 19 lint findings repaired across `api/`, `execution/` (18 unused `noqa`, 1 union ordering); 15 files brought to `ruff format` style; CI's `ruff>=0.9.0` pinned to `ruff==0.17.0` so the formatter cannot change under the tree between runs. | The exact CI command was run verbatim: `Found 19 errors` and `15 files would be reformatted` before, `All checks passed` and `753 files already formatted` after. `core/event_bus.py` before/after compared by AST to prove the format pass changed no semantics. | **LANDED** |
| F-74 — the lint gate did not watch the new packages (2026-10-13) | CI's ruff scope widened from 11 paths to every production package (`ai/`, `database/`, `devices/`, `monetization/`, `persistence/`, `scripts/`, `social/`, `tracing/` added). Repairs inside them: the `ImageryState` collision in `devices/__init__.py` (two different enums under one name, the second shadowing the first — the map-layer one is now `MapImageryState`, nothing removed), a rebound loop variable in `ai/core/review_store.py`, a duplicate `hashlib` import in `scripts/correction_register.py`, and thresholds in the geo contracts named (`_LISTING_STALE_AFTER_DAYS`, `_POSITION_FRESH_WITHIN_S`, `_PRECISE_ACCURACY_M`, `_LAT_LIMIT`, `_LON_LIMIT`, `_MAX_REDACTION_DEPTH`) with `pairwise()` replacing `zip(seq, seq[1:])`. | `devices/` held 26 findings and `ai/` 3 at `f561366`; both clean now, and the gate's own command passes on 753 files. `tests/unit/test_the_lint_scope_covers_the_operative_packages.py` **4/4**, with **four negative controls** (package dropped from check; from the format check; ruff unpinned; a path that does not exist) — the first draft of that test passed with `devices/` removed because a comment named the package, which is what the control caught. | **LANDED** |
| F-71 — the live feed reconnected once a second (2026-10-13) | `core/event_bus.py`: the poll runs in its own task (`_poll_pubsub_once`) so a client-side `task.cancel()` can only cancel the reader (reported as an empty poll); a reader past `_POLL_TIMEOUT_S + _POLL_HARD_CAP_SLACK_S` raises `PubsubPollHungError` and goes through reconnect; an idle timeout keeps the same subscription instead of tearing it down. | Measured in the app's own log: one `connected to EventBus` pair per second, 51 in the window. **Injected defects:** direct in-task poll → the leaked-cancellation control fails; idle rebuild → the idle control fails (rebuilds the pubsub, `pubsub_calls == 2`); no hard cap → the hung-poll control fails (never reconnects). | **LANDED** |
| F-72 — the bus ended subscriptions by itself (2026-10-13) | `core/event_bus.py`: the circuit breaker now degrades instead of returning — `_delegate_to_local_fallback` sets `_degraded` itself (so it cannot re-enter the transport path and recurse) and keeps yielding from the in-process bus, which is where `publish()` routes while degraded. `kill_switch.py`: the cross-pod breach listener re-raises `CancelledError` instead of swallowing it (`# nosec B110`), the same uncancellable-task class as F-57. | 12 call sites read the bus with a bare `async for`; the docstring already promised "switches to local fallback when Redis is permanently unavailable". **Injected defect:** breaker returns → `assert not task.done()` fails. 452 tests pass across every affected family (`test_core_main_loop`, `test_execution_modules`, `test_fix_router_*`, `test_gatekeeper_*`, `test_news_blackout_windows`, `test_core_strategy_engine`, `test_kill_switch_redis_latch`, `test_agent_bus_and_task_graph`, `test_event_bus`). | **LANDED** |
| F-62 — the deployment path could not run (2026-10-13) | `.github/workflows/deploy.yml`: the four `workflow_dispatch` inputs the guard already required (`verified_commit`, `verified_run_id`, `verified_artifact_id`, `verified_artifact_digest`) are declared and required; one `envs:` key forwarding `DEPLOY_COMMIT`; the drift block closed with `fi` (it closed with `}`, so the step was not valid bash) and writing `tracked.patch` + `untracked.tar.gz` into one directory; `git cat-file -e "${DEPLOY_COMMIT}^{commit}"` and `test "$(git rev-parse HEAD)" = "$DEPLOY_COMMIT"`. `k8s/k8s-deployment.yaml`, `deployments/k8s/deployment.yaml`, `k8s/argocd-app.yaml`: `@sha256:${HOPEFX_RELEASE_DIGEST}`, the placeholder `release.yml` already substitutes. New control in `tests/unit/test_immutable_deployment_release_gate.py`: `bash -n` on the extracted remote script, with the exact `}` as its negative control. | `bash -n`: exit 2 → 0. The release `sed` now yields the digest from all three manifests (before: the committed tag, silently). **42 passed** (was 10 failing nodes). No deploy was run — needs `VPS_*` secrets and the protected `production-deploy` environment. | **LANDED** |
| F-61 — the candidate gate can be run bare (2026-10-13) | `scripts/ci/gate_candidate_model.py`: `_REPO_ROOT = Path(__file__).resolve().parents[2]` inserted on `sys.path` above the `from ml.oos_skill import …` import, matching `gate_e_dead_files.py`. The gate now refuses the candidate it was asked about instead of dying on the import path. | Bare: `ModuleNotFoundError` → `BLOCKED — candidate artifact missing or empty: advanced_oos.pkl`, exit 1, from the repo root and from an unrelated directory; with `PYTHONPATH=.` byte-identical to before. 8 passed in `tests/unit/test_candidate_model_gate.py`; the injected defect (block removed) fails exactly the new test. | **LANDED** |
| F-60 — the sidecar digest has one declaration (2026-10-13) | `ml/artifact_provenance.py` (new): `SIDECAR_DIGEST_FIELDS` (`model_sha256` canonical, `artifact_sha256` the alias the shipped sidecar and the freshness path carry), `sidecar_digest()`, `recorded_digest_fields()`, `digest_matches()`. The four readers now go through it: `ml/verify_model.py` (both checks **and** the trade-ledger check), `ml/inference_engine.py::_model_training_time` (absent digest stays allowed and reported; a self-contradicting sidecar refuses), `portfolio/strategy_allocator.py` (pod seeding, with the reason logged instead of \"mismatch\"). `tests/unit/test_gate_d_model_accuracy_injections.py`: the mirror now carries the module the verifier imports, and the real-tree assertion no longer expects the defect's own message. New tests: `tests/unit/test_the_sidecar_digest_is_read_by_name_not_by_habit.py` (34). | `python -m ml.verify_model` bare: two `model_sha256` refusals → one true one (`trade evidence unavailable`). CI form unchanged: `PAPER QUARANTINE`, exit 0. Allocator warning gone. 34 passed; 135 passed across the five digest-adjacent files; 263 passed across the eleven inference files. Five injected defects each failed exactly their tests in a disposable copy, then the copy returned to 34 passed. | **LANDED** |
| A register status the code did not measure (2026-10-13, MC-14) | `scripts/correction_register.py`: both model probes now read `ml.inference_engine`'s own seams — `_saved`, `_model_training_time`, `InferenceEngine._load_meta` — so there is one implementation of "when was this model trained" and it is the one the platform trades on; the parallel `_model_path` / `_model_training_time` / `_model_metadata` helpers are deleted. `docs/audit/CORRECTION_REGISTER.md` regenerated; `docs/API_ENDPOINTS.md` regenerated (8 `/api/devices/*` routes had shipped without it). Also the backlog's own landed table: one row carried a fifth cell and two pipes inside a code span split another, so two rows of the record rendered wrong; both are now four-cell rows with the same text. | The probe preferred `validated_at` over `trained_at`, so it reported an **87-day disagreement the platform did not have** while the register's prose described the corrected comparison — a document claiming a fix the tree did not contain, in the file whose status column is supposed to *be* the measurement. `tests/unit/test_correction_register_gate.py` **6 failed / 18 passed** before (**identically in a pristine worktree at `2c44b25`**) and **24/24** after; `--check` now agrees at **104 findings · OPEN 2 · PARTIAL 6 · OWNER 5 · UNVERIFIED 0 · FIXED 91** (was OWNER 6 / FIXED 90); `doc_metrics --check` 0 drifted; `docs_freshness` 0 blocking. | **LANDED** |
| The Redis protocol stand-in, in the tree (2026-10-13) | `audit-2026-10/redis_protocol_standin.py` (new): serves the Redis protocol over loopback with `fakeredis.TcpFakeServer`, refuses any non-loopback bind, has a `--check` mode, takes `--requirepass` (defaulting to `$REDIS_PASSWORD`, added by F-88 so the emulation stops refusing the credentials the deployment holds and stops turning a healthy deployment into fail-closed 503s), and states in its own docstring that it is an emulated server, that it serves a client which never authenticates — unlike a real `redis-server`, recorded as **MC-18** so it can never be cited as evidence that an unauthenticated client is refused — and that claims needing real Redis semantics stay unverified. `audit-2026-10/bootstrap.sh` gained it plus the journal, migration and register suites in its verification block. | This host has no `redis-server` binary, so 11 integration tests were unrunnable. With the stand-in up, `tests/integration/test_record_routes_resolve.py` was **7 passed / 1 error** — the error being F-57, the shutdown hang, which was pre-existing. **After the 2026-10-13 fix the same file is 7 passed / 0 error in 5.3 s, nine consecutive runs** (the 1 error was not a failing test: it was a teardown that never returned). The capability now lives in the repository instead of in a chat log, which is what the owner's reset-proofing instruction asks for. | **LANDED** |

---

## 6. Unfinished and blocked, stated plainly

**Landed this session, in order:** WP-01, WP-03, WP-04, WP-05, WP-06 (a)(b), WP-02, WP-07 step 1,
WP-07 step 2 (with `/journal/:id` blocked on F-49), WP-08, WP-09, the device and geospatial framework,
the location/map cluster, the **operative layer** (execution, the job-runner adapter class, the
`/api/devices` sub-router, the Devices tab), the four owner-reported defect fixes, four repairs to
controls that were red before this turn, and the **undefined-name sweep** — which repaired the AI
memory write door (54 failing tests), the job runner's start-up, the paper clock's already-running
guard and two of my own latent defects, and left a test that keeps the class out (F-55). Each has a row in §5 with its commands and results.

### F-55 — the undefined-name class (2026-10-13)

**Fixed, and made repeatable.** Six sites in four files used names their modules never defined
(report §10). Three were live defects — the job runner could not start, the AI memory write door
raised on every call, and the paper clock's already-running guard raised instead of preserving the
run; three were latent or cosmetic, two of them mine. The sweep is now a test that asserts zero
findings, asserts the population it examined, and demonstrates on a scratch file that it does report
F821. **What this does not claim:** F821 is one rule. A name that exists but is wrong, a call with the
wrong arity, an attribute that no longer exists and a branch that never executes all pass this sweep.

**The residue is closed (2026-10-13).** That last sentence used to end "and the Python under
`frontend/` and `audit-2026-10/` (14 files) is excluded on purpose — that is not the production tree."
Half right: they are not production, but `audit-2026-10/` holds the tools this audit runs — the route
extractors, the browser harnesses, the injection controls — and a tool that dies on its own undefined
name is a defective tool. The exclusion is gone (`static` stays: a build output, not a source tree), the
sweep reads **19 more files**, and a fourth test asserts the scope as a *property* rather than trusting
it: it runs the same check over each tree with no exclude list, asserts the population under
`audit-2026-10/` is still ≥15 files so the check cannot pass over an empty tree, and asserts neither tree
is back in `EXCLUDES`. Both directions were injected into a disposable worktree and both failed the
suite: an undefined name appended to `audit-2026-10/analyze-anatomy.py` (`F821 … never_defined_anywhere_in_this_module`,
caught by the sweep), and `audit-2026-10` put back into `EXCLUDES` (`AssertionError: the sweep is
skipping ['audit-2026-10']`, caught by the scope test).

### F-56 — the capability screen was cleared by its own subject matter (2026-10-13) — FIXED

**Fixed, and the fix was neither of the two candidates.** The screen reported a row as reached-but-
called, so the disagreement looked like a question about the row. It was a question about the
instrument: `scripts/capability_callers.py` searched every file ripgrep could read, so a symbol named
in a **Markdown document counted as a production caller**. `docs/**` was excluded from the start;
`audit-2026-10/**` was not, and the audit documents name the symbols under review. Measured by running
the sweep both ways over one tree: **0 rows flagged when any file may be a caller, 23 when only source
may be**. The two failing tests were the canary for a screen that had been reporting an empty list.
The sweep is source-scoped now, `test_capability_screen_triage.py` is 11/11, and three new tests in
`test_capability_callers.py` (14/14) pin the property — all three failing on the untouched tree.
**What this changes for the owner:** the screen now produces 23 rows of real triage signal instead of
none, which is a work queue rather than a defect, and it is listed in `bootstrap.sh` so it survives
a reset.

### F-57 — the application does not shut down (2026-10-13)

**Confirmed defect. Pre-existing, measured in both trees, and on the fix-list rather than in a note.**

`tests/integration/test_record_routes_resolve.py::test_alerts_route_is_registered_and_gated` **passes**,
and its teardown then fails: `TestClient.__exit__` → `starlette/testclient.py:528` → anyio's
`start_blocking_portal` → `thread.join()` never returns, and `pytest-timeout` kills the process at
**120 s** with `Failed: Timeout (>120.0s) from pytest-timeout`. Measured in the working tree and in a
pristine worktree at `2c44b25`: **1 passed, 1 error, 125.7 s** in both, so this is not a consequence of
the work landed here.

Why it is a defect rather than test hygiene: a shutdown that never completes is what turns a rolling
restart into a forced kill, and a forced kill is how a deployment loses in-flight state. The same
behaviour is visible in the journal work — the alerts client is the one whose app instance starts the
live-tick stream (`api/ws_live.py:946`, `EventBus subscribed to channels: ('hopefx:tick',)` repeats in
the log), which is where a shutdown that joins an unbounded task would stall. The next step is to name
the non-terminating task and bound the lifespan's shutdown, not to lengthen the timeout: a longer
timeout would hide the same defect and would be the "control that cannot fail" in reverse.

**FIXED 2026-10-13 — and the next step was the one this note asked for: name the task, bound the exit.**
A watchdog installed around `asyncio.Runner.close` dumped `asyncio.all_tasks()` from inside the hung
loop and named three tasks, all `cancelling`, all parked in `EventBus.subscribe`. The cancellation path
consumed the cancellation (`except asyncio.CancelledError: … return`) and awaited `pubsub.unsubscribe()`
with no deadline on a peer that was by definition already in trouble. The root causes turned out to be
**three**, not one: the consumed cancellation (F-57), a client-side timeout that cancels the
*subscriber* and ends the subscription once a second (F-71), and a circuit breaker that ended
subscriptions instead of degrading them (F-72). All three are fixed in `core/event_bus.py`, each with a
control that fails when its fix is reverted (6 injections, 6 failures) and a measured before/after:
**51 reconnects and a teardown killed at the timeout → 1 reconnect and 4.94 s**. Details in
`FINDINGS.md` §F-57/§F-71/§F-72. The lifespan's own shutdown sequence was not changed — it was joining a
task that could not be cancelled, not the other way round.

### F-58 — the order-intent store was bound to one event loop (2026-10-13) — FIXED

**Two root causes behind 11 failures in the full suite, both real.**

`position_manager` is a process-global singleton and `init_position_manager` wires its Redis
store during **one** loop's startup. A `redis.asyncio` client's connections belong to the loop
that created them, so entering that store from a different loop raised
`RuntimeError: got Future <Future pending> attached to a different loop` — which
`TradeExecutor._refuse_if_unresolved_intent` converts into *"Cannot verify prior order outcomes;
replacement order refused"*. Fail-closed in the right direction, wrong in availability: the client
never becomes usable again, so **every** order from that loop is refused afterwards. A rolling
restart, a reloading dev server or a second loop in a thread left the box unable to trade.

`AsyncRedisStateStore` now accepts a **client factory** and re-derives a client for the running
loop; `init_position_manager` passes one. An injected client with no factory behaves exactly as
before, so nothing that worked changed silently.

Fixing the loop defect exposed the one behind it: with a real store wired, one test's journalled
order intent made *every later test in the process* refuse its orders
(`Unresolved order hopefx-…; reconcile with the broker before a replacement entry`). That refusal is
correct in production, where a human reconciles, and wrong as an inheritance between tests, so
`tests/conftest.py` now clears the order-intent journal before **and** after every test — the
session sweeper only covered the paper broker's `pytest:<token>:` namespaces, and this journal is
not in one of those.

**Measured:** in the full suite 11 of the 19 tests in `tests/unit/test_crash_recovery.py` failed,
all in `TestFilledOrderIsNeverAbandoned`, while the file passed alone. Reproduced in-process with a
probe that wires the store exactly as the app does (`pytest audit-2026-10/loop_probe_first.py
tests/unit/test_crash_recovery.py`): **7 failed / 13 passed**, then **1 failed**, then **20 passed**
in two consecutive runs. New test file
`tests/unit/test_the_state_store_follows_the_event_loop.py` (**3/3**) pins the contract on fake
clients and the *mechanism* on real transports; on a pristine worktree at `2c44b25` it fails **2 of
3** — and the third records that an injected client with no factory still cannot cross loops, which
is what the factory exists for.

### F-59 — the audited broker invocation crashed for every scope-less context (2026-10-13) — FIXED

`ai/capabilities/broker.py::invoke_audited_enveloped` computed its record's binding with
`authorization_binding_hash(..., context.active_scope)`, and that helper refuses an empty scope
(`ValueError: scope is required`). `BrokerContext.active_scope` **defaults to empty and is allowed
to be empty**, and the capability gate refuses a scope only when the adapter's metadata demands one
— so an ordinary scope-less invocation died with an unhandled `ValueError` *before any started
record was written*: the attempt left no audit trace at all, which is the opposite of what that path
exists for.

`core/ai_tool_permissions.audit_binding_hash` is the audit-side binding: same digest, with absence
represented by the marker `<none>`. It cannot collide with a real scope, because active scopes are
validated against `[A-Za-z][A-Za-z0-9_.:-]{0,127}` and no such value begins with `<`. The
approval-side guard is untouched and still refuses an empty scope, and type strictness is unchanged:
a non-text scope still raises `TypeError`.

**Measured:** 10 failures in `tests/unit/test_capability_broker_audit.py` plus
`test_capability_reference_vertical_slice.py::test_reference_vertical_slice_status_invoke_provenance_and_audit`,
all `ValueError: scope is required` from `core/ai_tool_permissions.py:178` — reproduced in this tree
before the fix and stable (they failed identically alone and with the app's store wired first, so
this was never an ordering artefact). After: **51 passed** across the five capability/broker files,
including `test_tool_authorization_binding.py`, which still asserts the strict refusal this fix
deliberately did not weaken.

**Open, needing the owner's decision or view** (extracted so nothing has to be asked twice):
**F-52** the operative surface has no persistence — the store and the restart-reconciliation rule are
decisions, not patches; **F-53** the `social → database` and `*/ → persistence` edges are recorded as
measured and not endorsed — a repository layer is a review decision. **F-49 is fixed** and **F-48 is the
last item that was "documented, not patched"**, which the owner's 2026-10-13 instruction removes: it is
next.

### F-60 — four readers, two field names, one artifact digest (2026-10-13) — FIXED

**The finding.** `scripts/ci/gate_d_model_accuracy.py` was one of two gates that fail when every
`scripts/ci/gate_*.py` is run bare. Its report said
`advanced_oos_meta.json model_sha256 is missing or disagrees with active artifact`. Nothing was missing and
nothing disagreed — the sidecar records the digest under `artifact_sha256`, and that value equals the
recomputed digest of `advanced_oos.pkl` **and** the registry's `sha256` for `xgb_horizon5_v3`. Four readers
asked for the digest by name and had picked two different names:

| reader | asked for | behaviour before |
|---|---|---|
| `ml/verify_model.py::verify_live_evidence` | `model_sha256` | refused |
| `ml/verify_model.py::verify` | `model_sha256` | refused |
| `ml/verify_model.py::validate_trade_evidence` (the ledger) | `model_sha256` | refused |
| `ml/inference_engine.py::_model_training_time` (freshness) | `artifact_sha256` | passed, and **silently skipped** the check when neither name was present |
| `portfolio/strategy_allocator.py` (pod seeding) | `model_sha256` | logged *"Production pod not seeded: active model artifact mismatch"* and declined to seed |

So the gate could not be passed by an artifact produced by the path that wrote the sidecar — a control that
cannot pass, the mirror of the "control that cannot fail" this backlog keeps finding — and the one reader that
did read the right name was also the one that would stay quiet if the name ever changed again.

**The fix.** `ml/artifact_provenance.py` (new): `SIDECAR_DIGEST_FIELDS`, `CANONICAL_DIGEST_FIELD`,
`sidecar_digest()`, `recorded_digest_fields()`, `digest_matches()`. Canonical is `model_sha256`, because that
is what the only writer in the tree (`ml/train_advanced.py`) produces; `artifact_sha256` is read because that is
what the shipped sidecar and the freshness path carry. Two known fields that disagree yield **no** digest. The
freshness path keeps working on an absent digest — the binding there is the registry entry, checked against the
recomputed digest first — but reports the absence, and refuses when the sidecar contradicts *itself* rather
than downgrading a contradiction to an absence.

**Measured.** `python -m ml.verify_model` bare: two `model_sha256` refusals → one refusal naming the true
remaining reason (`trade evidence unavailable … No such file or directory`; this repository ships no live
ledger). `ENVIRONMENT=testing ML_CI_MODE=true python -m ml.verify_model --ci-quarantine`:
`PAPER QUARANTINE (no live evidence) — active=xgb_horizon5_v3 sharpe=1.52 n_trades=2016 horizon=5
state=quarantined`, exit 0, before and after. `StrategyAllocator()` at `2c44b25` logs the spurious mismatch
warning twice; in this tree, not once.

**Evidence.** `tests/unit/test_the_sidecar_digest_is_read_by_name_not_by_habit.py` — **34 tests** over the four
readers and the declaration. Five injected defects in a disposable copy each failed exactly the tests that name
them (single-name lookup in the verifier / the allocator / the freshness path, the contradiction rule removed,
values stringified), and the copy returned to 34 passed after every restore.
`tests/unit/test_gate_d_model_accuracy_injections.py` gained `ml/artifact_provenance.py` in its mirror — a
mirror of a module that imports something is not a mirror without it — and its real-tree assertion stopped
expecting the defect's own error message.

**Also folded in, and honestly labelled:** `docs/audit/2026-10-08-full-repo-verification.md` §7 had recorded
Gate D as *"not a defect — my first run was wrong, not the gate"*. The CI half of that was right; the bare half
was a real defect and is now corrected in place, with the old wording kept so the correction is legible.

### F-61 — the candidate gate could not be run bare (2026-10-13) — FIXED

`scripts/ci/gate_candidate_model.py` imports `ml.oos_skill` at module level and the retrain workflows set
`PYTHONPATH: .`, so CI never noticed. Bare — one gate at a time, the way a developer runs
`scripts/ci/gate_*.py` — it raised `ModuleNotFoundError: No module named 'ml'` before reaching the candidate it
was asked about. Its job is to fail closed *and legibly*; a traceback naming the import path does neither, and
every sibling that imports project code (`gate_e_dead_files.py`, three lines) already inserted the repository
root.

**Fix:** the gate computes `_REPO_ROOT = Path(__file__).resolve().parents[2]` and inserts it on `sys.path` above
the import. Measured: bare → `Candidate promotion-readiness gate BLOCKED — candidate artifact missing or empty:
advanced_oos.pkl`, exit 1, from the repository root *and* from an unrelated directory (before: `ModuleNotFound`
both times); with CI's `PYTHONPATH` the output is unchanged. No verdict changed — the gate refused before and
refuses now; only the reason a bare run reports did.

**Evidence:** `tests/unit/test_candidate_model_gate.py` — 8 passed, including the new subprocess test that strips
`PYTHONPATH` and runs from outside the repository; with the `sys.path` block removed in a disposable copy,
exactly that test fails and the other seven stay green. `docs/GATE_EVIDENCE.toml` row 71 carries the injection.

### F-62 — the deployment path could not run (2026-10-13) — FIXED

Ten baseline nodes described `.github/workflows/deploy.yml` and the Kubernetes manifests, and all ten failed.
Four defects, all measured:

1. **The remote script was not valid bash.** The drift block closed `if ! git diff --binary HEAD > "$drift"; then`
   with `}` instead of `fi` → `bash -n` reported `syntax error near unexpected token '}'` at line 24. Nothing in
   the suite parsed the step as shell — it is a YAML block scalar and the tests read it as text.
2. **Manual dispatch could never be admitted.** `workflow_dispatch` declared `deploy_sha`; the job's guard
   required `verified_commit`, `verified_run_id`, `verified_artifact_id`, `verified_artifact_digest` — undeclared,
   therefore empty, therefore unsatisfiable.
3. **The commit never reached the server.** Two `envs:` keys on the `ssh-action` step; YAML keeps the last, so the
   deploy commit was dropped and the remote `set -u` would have aborted on it.
4. **The release substitution had nothing to substitute.** `release.yml` seds `${HOPEFX_RELEASE_DIGEST}` into all
   three manifests; all three pinned a commit tag instead, so the released manifest carried whatever tag was
   committed and the `! grep` guard on the next line still passed.

**Fix:** four declared+required inputs; one `envs:` key forwarding `DEPLOY_COMMIT`; the drift block closed with
`fi` and writing `tracked.patch` and `untracked.tar.gz` into one directory; `git cat-file -e
"${DEPLOY_COMMIT}^{commit}"` and `test "$(git rev-parse HEAD)" = "$DEPLOY_COMMIT"` before the deploy script runs;
the three manifests on `@sha256:${HOPEFX_RELEASE_DIGEST}`. **Measured:** `bash -n` exit 2 → exit 0; the same
`sed` the release pipeline runs now yields `…@sha256:<digest>` from all three files (before: the committed tag);
**42 passed** across the three test files that specify this contract (was 10 failing nodes).

**Scope:** static repair and verification only. No deploy was executed — that needs `VPS_*` secrets, the protected
`production-deploy` environment and a successful CI run for the exact commit. This is not a claim that the path
now deploys; it is a claim that it now parses, admits its declared inputs and binds the released digest.

### F-63 — the migration chain moved, and two assertions were pinned to one head (2026-10-13) — FIXED

`test_approval_persistence_migration.py` asserted `script.get_heads() == [REVISION]` for the approval revision.
WP-03's follows relation (`e7f8a9b0c1d2`) broke that earlier in this session and F-49's journal snapshot columns
(`a9b8c7d6e5f4`) kept it broken — both legitimate migrations landing on a chain that was never wrong
(`gate_i_migration_chain`: *41 migrations, valid linear chain, head `a9b8c7d6e5f4`*; `alembic upgrade head`
exit 0). The test is now chain-relative: exactly one head, the revision is on the chain, `upgrade head` lands on
head — plus a new assertion that downgrading to `b7c8d9e0f1a2` removes F-49's snapshot columns, which is the only
place in the suite where a later migration's `downgrade()` is exercised at all.

**Evidence:** 3 passed. Injected defect 1 (a stray migration creating a second head) → all 3 fail, `alembic heads`
lists two. Injected defect 2 (the F-49 `downgrade()` stops dropping columns) → exactly the reversibility test
fails.

### F-65 — "no serving model" was reported as "no model" (2026-10-13) — FIXED

The pointer names `xgb_horizon5_v3`, whose state is `quarantined` by design (A0 fix #2; `_PROTECTED` pins it), so
`active_version()` returns `None` — the serving gate working. Three reporting surfaces read that as "no model":
the superadmin status tile lost the baseline while the sibling models list showed it, the decision engine called a
quarantined record "no registered model", and the loader skipped digest verification entirely in any
non-production environment. One accessor (`declared_identity()`) answers the identity question without weakening
the serving gate; the status now carries the record's name and state, the skill report carries the state and the
missing evidence key, and tracked bytes are digest-enforced whatever the environment.

**Evidence:** 51 passed; two new controls; six injected defects each produced their expected failure.

### F-66 — a test that passed only while the shipped sidecar was damaged (2026-10-13) — FIXED

`test_verify_model_passes_on_the_shipped_registry_unchanged` asserted a live refusal containing `model_sha256`,
which only happens when the shipped sidecar has lost its digest field. On the committed tree the live refusal is
the missing artifact-bound ledger instead, so the test failed standalone while passing in both full-suite runs — it
measured whatever a mid-run artifact write had left in the shipped directory. It now asserts the committed
bundle's actual shape (canonical digest recorded, no ledger committed beside it, quarantine accepts identity, live
validation refuses and names the ledger).

**Evidence:** 14 passed; four injected defects each produced their expected failure.

### F-64 — a live money table sat in neither list (2026-10-13) — FIXED

`test_the_unconverted_tables_are_listed_rather_than_forgotten` failed in both full-suite runs on
`trade_journal.entry_price | exit_price | pnl`: a live table (created by `n1o2p3q4r5s6`, snapshot columns added by
the head revision `a9b8c7d6e5f4`) storing money as `Float` while listed in neither the converted set nor the
deliberate-float set. Conversion is *not* the fix here — `api/journal.py` binds float end to end (`float | None`
models, raw `INSERT`/`SELECT`), so an exact column under a float binder is the boundary bug the module's docstring
forbids. The table is now listed **with its reason**, the list became a reason-carrying mapping, and four controls
enforce it: a real reason per entry, no overlap between the lists, no name that is no longer mapped, and no entry
whose money columns have all become exact (a stale excuse).

**Evidence:** 17 passed; seven injected defects in a disposable copy each produced their expected failure, and the
coverage check still bites after the set→mapping change.

### MC-15 — five of the baseline's 76 nodes were artifacts of the run overlapping the edits

The first full-suite log's last write is `10:06:33`; F-49's commit is `10:13:44`. Three
`test_failed_migration_refuses_to_start.py` nodes failed because that file computes `HEAD` at import (its own log
text shows `target head=a9b8c7d6e5f4` while the constant said `e7f8a9b0c1d2`), and two
`test_migrated_schema_matches_models.py` nodes failed because F-49's migration file existed for that instant
without the model columns it pairs with. Re-measured together on the committed tree: **42 passed, 3 skipped**.
Named rather than absorbed, so the 75-node denominator is not quietly inflated — and the second full run, started
after these fixes, is the coherent re-measurement.

### F-67..F-70 — ten more nodes, four root causes (2026-10-13) — FIXED

Measured one file at a time in a disposable worktree of the committed tree: **10 failing nodes, 4 causes.**

| finding | nodes | root cause | fix |
|---|---|---|---|
| **F-67** | 4 (`test_audit_caller_inventory.py`) | `ai/tools/bus.py:314` called the low-level `audit.record_call`, so its records read `legacy_best_effort`; a *permitted* call refused for an unavailable audit sink raised **before** the bus appended its own entry, so the ring did not hold it; `api/safe_agent_platform.py:483` did not state its `require_durable_audit` classification | the bus picks `record_high_impact_call` / `record_low_impact_call` from the registry's risk; the ring entry is written before the refusal, marked `dispatch: durable_audit_unavailable`; the model caller states its classification like its three siblings |
| **F-68** | 3 (`test_two_factor.py` x2, `test_qr_secrets_stay_local.py`) | the TOTP paths refuse without `CONFIG_ENCRYPTION_KEY` — correctly — and the unit suite never provided it, while CI exports it in five places. The nodes were measuring the shell | `tests/conftest.py` `setdefault`s `CONFIG_ENCRYPTION_KEY` and `CONFIG_SALT` with CI's values; the refusal controls `monkeypatch.delenv` and still assert the refusal |
| **F-69** | 2 (`test_department_markets_execution.py`) | two assertions demanded `human_approval_required` for cases where the approval gate had passed and a different gate refused (`live_tool_requires_live_mode`, `tool_not_implemented`) | the assertions name the gate that refused; the first test now also checks the approval-absent refusal, which is what its docstring claimed |
| **F-70** | 1 (`test_docs_registry.py`) | `docs/audit/2026-10-10-cross-repository-integration-gates.md` was on disk and in no registry entry | registered via `scripts/docs_registry.py --generate`, then enriched with an owner and a note naming what its evidence covers |

**Numbers:** F-67 — 4 nodes -> 4 passed, 32 passed across the three audit/bus files. F-68 — 3 nodes failing
-> **186 passed** across the five affected files, with the refusal controls green in both states. F-69 — 2
nodes -> **97 passed** across the six files that pin these reason codes. F-70 — 21 passed,
`docs_registry --check` `0 blocking, 1 baselined`.

**One state-leakage observation, stated as observed and not as diagnosed.** In the pre-fix batch,
`test_profile_avatar_upload.py::test_upload_stores_and_serves_image` returned a **500**; alone, in every
pair with the other files of that batch, and in the same batch after these four fixes, it returns **200**.
A deliberately failing durable sink did not reproduce it. So the mechanism was a global left behind by the
*failing* tests — the class F-58 and F-59 came from — and it disappeared with them, but it was not
isolated, and it is recorded as an observation rather than explained.

**NOT landed — and why:**

* **WP-07 step 3** (blotter columns and saved views) and **WP-10 / WP-11** — `NEEDS-DESIGN-APPROVAL`.
  **WP-12's UI half now has its approval artefact** (`docs/audit/prototypes/WP-12-alert-to-incident/`, see
  §2 WP-12), verified PASS by `prototype-traverse.mjs` against a six-defect injected control. The same route
  is open for these three, so building their review surfaces is unblocked work rather than waiting — one
  approval, then no prototype may be copied into production.
  `flow-by-flow` rule 5 requires a `flow-prototype` approval surface before a major UI/UX change; that
  surface exists in-repo at `.claude/skills/flow-prototype/` and has not been run for these. Building them
  without it would ship a major interaction change with no approved prototype, which is the one thing the
  repository rule is explicit about.
* **WP-06 (c)** — the `--bull` 3.69:1 band (F-38): a palette decision, carried as a ratchet
  (`FRONTEND_LIGHT_PALETTE_DEBT.json`) so it cannot get worse.
* **WP-12** — backend half landed; the UI half's approval artefact is written and awaiting the verdict
  (`docs/audit/prototypes/WP-12-alert-to-incident/`). Nothing was built into `frontend/src/`.
* **F-48** (`/api/signals/alerts` has no owner) — remedy designed but deliberately not started: an owner
  column plus scoping is a data-model change and its own package. Mitigated in WP-07 step 2 (the alert
  record page reads only the ownership-checked `/api/alerts` family, asserted by a test).
* **F-49, second half only** — the journal now stores and returns an entry (§5), but `trades` still
  holds 0 rows after a filled order, because the paper broker keeps its fills in its own session state.
  A client naming a `trade_id` therefore still meets the honest 404. The writer that puts a fill into the
  ledger is its own package: it touches the broker's fill path, so the trading safeguards have to be
  re-verified around it rather than an insert dropped in.

**Known limits of WP-08, stated rather than implied:**

1. It is a **contract, not a display**. Nothing in the UI renders it yet; that needs the `flow-prototype`
   approval. The plan's 64 panels remain undescribed in the UI.
2. `permission`, `source_dataset`, `calculation_or_model_version` and `related_entity_ids` are returned
   as `null`/`[]` and named in `unstated`, because the display plan does not state them. They are not
   silently guessed.
3. Freshness is reported **per panel class, not per panel**: a panel fed by market data gets the feed's
   measured state; a panel fed by stored records gets `null` and a basis saying the platform exposes no
   per-record freshness probe. Neither is invented.
4. The registry's `type` for 28 of the 64 panels is `unknown` with `type_basis: null`, because no
   keyword rule matched. An absent type is reported as absent rather than defaulted to `chart`.
5. ~~`gate_package_ownership` fails — **21 violations**~~ — **SUPERSEDED 2026-10-13.** The count (21, from a
   filtered `grep` that had earlier said "3") was accurate when written, and the limit no longer holds: the
   register was repaired (23 violations at `2c44b25`, see §3, *Repairs found while verifying*) and the gate
   now exits 0 — *"Package register and import edges match the repository"*. Kept rather than deleted, because
   a limits list that quietly loses the limits it worried about stops being a limits list.

**Known limits of WP-09, stated rather than implied:**

1. **No Docker was executed.** The corrected `COPY` in `deployments/docker/Dockerfile` is verified by
   derivation — the stage's `WORKDIR` plus the Vite `outDir` — not by building the image, because this
   sandbox has no Docker daemon. That is the same limitation F-32 recorded for the *original* defect, and
   it is why the derivation exists rather than a line-number assertion: the checker recomputes the path
   from the two files that decide it, so it stays right if either moves.
2. **The gate deliberately does not require a build to have run**, because a CI gate can run before the
   build step and one that fails for "no index.html yet" gets ignored. `scripts/frontend_artifact.py
   --require-build-output` is the form for when a build is expected; it was run against the real build on
   disk and passed.
3. The root `Dockerfile` was already correct and was left alone apart from being *checked* — it is covered
   by the same resolver, so it can no longer drift silently either.


## 2026-10-15 continuation — trade-table slice and dependency follow-up

- **Landed implementation, not a new requirement count:** F-41's `/trade` positions panels now
  sort nine columns, filter instrument/side/position state, recover from empty filters, and open
  real position records. Global F-41 remains open. The read-only flow and its remaining limits
  are in `FINDINGS.md` §F-41 (2026-10-15 progress).
- **F-143 fixed:** a filtered confirmation no longer invokes the account-wide close endpoint.
  Reviewed IDs/sizes are bound and revalidated before every send; partial/unknown outcomes
  cannot clear the whole book. The separate page-level account-wide action is retained.
  Register key `AUDIT-2026-10-F143`; 23 workflow cases and the final 267-file / 3,623-test frontend
  run pass. Both-theme live verification reviews/cancels only; it does not claim venue execution.
- **F-144 was OPEN at b98d95b; now remediated for the measured npm chains.** The selected
  private braces patch is source-attested and tested; the primary CSS is unchanged and the
  Tailwind major trial was not adopted. Registry-only zero is not proof of a file dependency.
  Root Python security refresh and six still-unfixed pairs are recorded in the continuation
  below. GitHub alert-detail reading still requires an app permission; git push works.
- **MC-21 corrected:** the remaining-list now uses the app's parser and keeps distinct findings
  even when rank/ID labels collide. No finding was deleted or renumbered. The list and app agree
  at 88 records / 77 fixed / 11 not closed. Those counts are not the number of unbuilt contracts.

Existing DEV/GEO/EXT acceptance rows, WP-07 step 3, WP-10 and owner decisions are not retired by
this slice. `REMAINING.md` continues to enumerate the larger build and unaudited work.


## 2026-10-15 verified continuation — security and record integrity

- **F-144:** frontend and dashboard registry audits now report zero. Frontend selector-parser is
  7.1.6; the unpatched braces release is replaced by the explicit private 3.0.3-hopefx.1 source
  patch, with original/patched hashes, 16 depth/consumer/integrity cases, 765 unmodified upstream
  cases and five copied-source negative controls. CI runs the actual local-patch tests; registry
  audit does not certify file dependencies. Compiled application CSS is byte-identical. A
  Tailwind 4 trial changed the design and was rejected. Dashboard's brace-expansion override is
  5.0.12; its bundle builds in isolation, not over the primary app.
- **F-145:** a rendered rerender/send case proved chat retained old Hub context; fixed without
  making client context authoritative. Full frontend lint is clear and sanitization equivalence
  covers all UTF-16 code units. Reference renderers are retained but not claimed operative.
- **F-45:** existing count arithmetic tests passed while the actual reader failed across async
  event loops. The owner-loop bridge repairs all three sync readers; public SQL aggregates are
  not a recent-page count, and incomplete outcomes cannot publish a win rate. Native/caller/
  performance/DSN cases and repeated live read-only requests verify the repair.
- **F-146:** audit service errors no longer pass as clean reports. The exact old npm policy
  passed an injected error; the new gate refuses it. 43 discovered gates / 43 with refusal
  evidence / 0 unproven; the Python job audits the actual production lock.
- **F-147:** multidict 6.9.1, oauthlib 4.0.0 and werkzeug 3.1.9 are resolved security updates.
  Only these three lock pins change; all numerical versions and OS markers are preserved.
  Actual PKCE, peer-client, C-extension leak and simulated Windows-predicate checks pass. Six
  existing upstream-unfixed chromadb/ecdsa/nltk advisory pairs remain explicit implementation
  work; neither a policy pass nor a local npm patch clears them.

Final frontend confirmation: **271 files / 4,410 tests passed**. Combined backend, dependency,
lock-delta and report controls: **109 passed**. The wider institutional/display/device/geo build
and owner decisions remain listed; these are defect closures, not additions to the 233 baseline
or retirements of DEV/GEO/EXT/120-proposal acceptance rows. No live trade, production deployment,
merge or model retraining was performed. See `FINDINGS.md` and the named JSON evidence.


- **F-148, final security check:** the config guard's staged-index/worktree bypass is repaired,
  values are redacted and candidate filtering avoids an evidence-size subprocess storm. 29
  injection cases pass; the actual entropy hook catches copied mjs/cjs credentials. Only
  individually audited public source/build hashes were added as baseline false positives.
  The live audit list is now 92 records / 83 fixed / 9 not closed; broader contracts and the six
  upstream-unfixed Python pairs are not thereby retired or declared safe.


- **F-149, control integrity of the repo-wide lint gate:** the documented non-negotiable
  "`ruff check .` is clean" was false at HEAD — **113 violations across 44 files** (69 audit
  instruments, 43 test files, 1 deployments script; zero production packages), byte-identical
  under the hook-pinned ruff 0.16.0 and requirements-ci's 0.17.0. The file-scoped pre-commit
  hook passed every commit while the repo-wide command failed: a gate whose documented scope is
  wider than its enforced scope. Remediated without weakening production gating — scoped
  `audit-2026-10/**` ignores (PLR2004/S108) with written rationale following the ruff.toml
  precedent for every other measurement directory; 44 safe autofixes kept; **2 reverted after
  hunk review** (a "safe" PLR1736 rewrite aliased `lines[i]` mutated in place inside the frozen
  F-126 codemod — replaced with three justified noqas); 31 manual behaviour-preserving edits.
  Both versions now report 0; py_compile 41/41; the 25 touched test files pass 394 / 1 skipped.
  Landing it through the installed commit gate then required three more honest steps: ruff-format
  normalised 33 touched files (battery re-ran after: **412 passed / 1 skipped**, ruff still 0
  under both versions); the reformatted fake fixture credential in
  `test_ai_operations_surface_api.py` moved off its audited secrets baseline and carries the
  repository's `# pragma: allowlist secret` annotation; and the coverage gate measured the one
  changed `deployments/` file at 67.13 % — satisfied by **adding**
  `tests/unit/test_deploy_frontend_verifier_fails_on_each_surface.py` (18 tests over every
  failure branch of the F-32 deploy verifier, module now **100 %**), not by exclusions or skip
  envs. Full suite and frontend were not re-run for this row. Evidence:
  `audit-2026-10/evidence/f149-ruff-gate-remediation.json`. The register carries the row (91,
  F-149).

- **F-150, package-ownership gate drift:** landing F-149 through the installed hooks triggered
  `gate_package_ownership.py`, which failed with **25 violations / 9 edges / 16 files** — none
  in the change set; a pristine-`d10da016` worktree reproduced all 25, and `git blame` spread
  them over 9 commits (saved views, superadmin stores, operative layer, the audit's own review
  surfaces). Invisible because the hook's file-pattern skips docs-only commits, hooks are
  opt-in per clone (`ddf2a15` landed 10 gated files ungated), and `tests.yml` excludes
  `arena/**` from CI. No `forbidden_importers` wall was violated. The nine edges were RECORDED
  in `package_register.toml` with file:line justifications in the register's own comment style;
  0 forbidden-field lines changed (diff-proven); gate exits 0; its 6-test suite, gate-evidence
  (43/43) and doc-metrics (0 drifted) pass. Recording is not endorsement — any edge can be
  vetoed by reverting its line. Owner residuals: CI branch triggers for `arena/**`; per-clone
  hook installation. Evidence: `audit-2026-10/evidence/f150-package-register-drift.json`.
  The register carries the row (92, F-150); the live counts move with both rows: **94 records
  / 85 fixed / 9 not closed**.

- **F-111, dark subtrees follow the theme (owner ruling executed):** the owner declined the
  keep-dark-with-declared-palette option — the light theme is light on every page, and nothing
  was deleted. The chart-bot palette tables (`design-tokens.ts` COLORS+SHADOWS, `types/nuclear.ts`
  severity/action/rl ladders) now emit theme tokens and alpha triplets; a new `resolvePaint()` in
  `lib/tokenColor.ts` resolves palette VALUES to concrete colours at every canvas call site
  (`CoreChart`, `NuclearCandleChart`, `NuclearEquityPanel` — chart-library option objects paint
  `var()` strings as transparent black), backed by 13 new `-rgb` triplet fallbacks verified
  declared in both `index.css` theme blocks, and the three canvases repaint on theme flip
  (`theme` in every painting effect's deps, the `CandleChart.tsx` recreate-on-theme precedent).
  The nuclear panels, `GeopoliticalPanel`, `AIOverlays`, the command-centre panel family
  (`AIIntelligence`, `VisualIntelligenceWorkspaces`) and the hub hull (`SurfaceView`) follow the
  theme; `NewsTicker` was already theme-following when re-checked. A live regression surfaced and
  was fixed en route: `SignalFeed`'s buy/sell buttons went green-on-green when their palette
  roles tokenised — re-inked to the F-109 on-colour pattern (`--on-gain`/`--on-danger`). Both
  bidirectional pin registries were retired in the same change (10 `theme_literals` entries,
  4 `dark_grounds_map.json` pins). The colour ratchet banked **568 → 456 literals / 87 → 76
  files** (12 files hit zero and left the record; the new `resolve_paint` regression test enters
  with 13 fixture literals, precedent `theme_literals.test.ts` at 35), which also banks the
  unbanked-literal note in HANDOVER §0.5.6. Closure contrast is COMPUTED from token values
  (honestly labelled — no headless browser in this sandbox); the computation reproduces the
  row's recorded browser measurements (1.10:1, and 2.85:1 vs 2.86:1 recorded) and gives
  light-theme `--text` on `--sunken` 13.38:1 where 1.1:1 was measured. New regression test:
  `frontend/src/test/resolve_paint_resolves_canvas_values.test.ts` (7 tests). Verification: tsc
  clean; vite build exit 0; the 9 theme/colour gates 67/67; full frontend suite counts in the
  commit message. Evidence: `audit-2026-10/evidence/f111-theme-token-migration.json`; FINDINGS
  row 58 is `**FIXED 2026-10-15**`; the live register reads **94 records / 86 fixed / 8 not
  closed**.
  Landing it required answering the `frontend-size-ratchet` hook, which fired on PRE-EXISTING
  drift (reproduced identical on a pristine-HEAD worktree; none of the three files is touched by
  F-111): `PositionsTable` 36→54, `Backtest` 0→3, `Dashboard` 26→27 — spacing literals landed
  ungated by `b98d95b` (the F-41 blotter), `9dfaec1` and the dashboard-pass commits, because
  hooks are opt-in per clone (the F-150 finding). The codemod reports 0 convertible sites
  tree-wide (`--anchor ultra` already ran; spacing conversion is a documented per-site owner
  decision). Owner ruling 2026-10-15: bank the baseline with recorded rationale, and
  hand-convert Dashboard's provable-DOM sites — done: 10 fontSize literals (10/11/12px) →
  `--fs-micro`/`--fs-label`/`--fs-body`, byte-identical at the default-stamped ultra tier,
  usage-traced to JSX style attributes only; Dashboard 27→17; 236/236 across the 8 test files
  that render it; ratchet adopted **1287 / 97** and `--check` exits 0. The rationale lives in the
  DENSITY-CANNOT-REACH correction-register entry; the spacing-token decision (new ultra-exact
  role tokens vs a nearest-token mapping that moves pixels) stays OPEN there.

---

## Owner's whole-application repair directive, 2026-10-16 — A–H mapped onto this backlog

[`docs/audit/ARENA_STANDING_IMPLEMENTATION_DIRECTIVE_2026-10-16.md`](../../docs/audit/ARENA_STANDING_IMPLEMENTATION_DIRECTIVE_2026-10-16.md)
is the owner's standing queue. It is deliberately **not** copied here; this is the mapping the
directive itself asks for ("map A–H to existing workstream/finding IDs; add new IDs only for
genuinely uncovered scope"), with one authoritative status per item. Everything below was read
against the tree and, where it says *verified live*, against the running stack on 2026-10-16 —
not against a document.

| Track | Where it already lives | Status at `9e30db099` | Next unblocked step |
|---|---|---|---|
| **A** AI-hub intelligence grounded in the Bops reference | Directive B slice 1/2 (`ai/hub/`, `ai/jobs/`, capability registry, kit identity), `docs/ai/BOPS_CAPABILITY_MAP_2026-10-16.md` | PARTIAL — job console, kit identity, capability registry live; the reference repository is **not available in this sandbox** (the directive's own rule: record the dependency, do not substitute) | connected-data assistant (slice 2) |
| **B** Reasoning, task execution, agent cooperation | `ai/departments/*`, `ai/tools`, `ai/jobs/runner.py`, memory surface | PARTIAL — registry + tools boundary + memory are live; multi-department handoff, cancellation and recovery evidence still owed | inventory callable vs runtime-proven departments |
| **C** Natural voice and responsive presence | `frontend/src/hooks/useVoice.ts`, `frontend/src/test/voice_speech_ownership.test.ts` (4 tests), `docs/ai/ACTIVE_PRESENCE_VOICE_HANDOFF.md` | IN PROGRESS — stale-audio cancellation fenced and tested; the real listen→transcribe→respond→playback flow needs a provider | provider wiring + permission-denial evidence |
| **D** Head and animated 3D background | `frontend/src/assets/ai-core/library-gold-head.png`, `frontend/src/hub/AGENTS.md`, `ai/media/{scene,supervisor}.py` (landed 2026-10-16) | IN PROGRESS — the static-only constraint is superseded by the owner's own scope update; the bounded scene contract and renderer supervisor are staged helpers with **no production caller** and no real worker | prototype review before production UI change |
| **E** Narrative into computed display surfaces | evidence panels `/api/evidence` (64 panels, live), `frontend/src/pages/intelligence/` workspaces | PARTIAL — panels resolve against served endpoints; the narrative→computed path is the unbuilt half | prove request→compute→display with a fail case |
| **F** Multi-panel media workspace | `frontend/src/pages/intelligence/workspaces/` | NOT STARTED — no measured 5/10/20-panel limit exists yet | measure supported limits first |
| **G** Every page becomes an operating surface | FINDINGS rows 1–111, `docs/audit/FRONTEND_HANDOVER.md`, `page_sweep_live`/`symbol_universe_on_every_page` tests | IN PROGRESS — this has been the spine of the programme; the router inventory and per-page probes exist | continue by user impact (trading → positions → orders → journal → performance → AI hub → admin) |
| **H** Financial truth and release blockers | F-201/F-204, journal contract (§0.21), paper lifecycle proofs | PARTIAL — the brokerless paper lifecycle and the journal contract are proven; **F-201 stays owner-blocked** (no retraining/promotion is authorised by this directive) | keep the stale-model status visible, never disable the age gate |
| **I** Whole-platform lifecycle maintenance department and workspace | new scope, no existing ID | NOT STARTED — genuinely uncovered; needs its own item before implementation | design + register the item |

**Live evidence taken this checkpoint** (booted stack: `bootstrap_dev.py` → redislite Redis with the
app's own password → uvicorn :8000 → admin/trader logins):

* `/` 200 · `/health` 200 `{"status":"alive"}` · `/api/health/ready` **`ready: true`, `failed_critical: []`**
* the safety chain, end to end and unplanned: the dev paper account sat **11.00 % below its
  $100,000 peak**, so `risk_manager` published `auto_halt:drawdown=11.00%>=10.0%` over Redis, the
  kill switch latched `ACTIVE`, `/api/health/ready` reported **503 `failed_critical: ["kill_switch"]`**
  and every protected route answered 503 — then the sanctioned operator path
  `POST /api/admin/resume` (admin role, `HOPEFX_KILL_SWITCH_TOKEN` from env) returned
  `{"status":"resumed"}` and readiness returned to `ready: true`. Nothing was weakened and no
  bypass was used; this is the control doing its job on state a previous session's seeded paper
  trades left behind.
* authenticated reads all answer truthfully: `positions []`, `orders {count: 0}`, `account balance
  100000.0`, `journal []`, `performance {total_trades: 0, win_rate: null}` (nulls, not fabricated
  zeroes), `feed-status {state: "outage", is_live: false, sources_up: 0/6}`,
  `provider-configuration` unconfigured, `ml/health {status: "degraded", model_loaded: true}` (F-201's
  staleness fields surfacing as designed), `regime {regime: "ranging"}`.
* role boundaries hold live: `trader` → `/api/ai-core/jobs/kits` **403 `Role 'admin' required`**;
  `admin` → `/api/ai-core/jobs/kits` 200 (control-plane catalogue), `/api/ai-core/jobs/verify` 200
  `{"allowed": true, "runnable": false, "runnable_detail": "handler_release_absent;
  security_review_pending…"}`, and `/api/ai-core/jobs/catalog` **503 with an actionable detail**
  (`set AI_JOB_RUNNER_URL … Nothing was dispatched.`) rather than an invented catalogue.

---

## Reference-integration queue (added 2026-10-16) — deferred under the feature freeze

Policy: `docs/ai/REFERENCE_INTEGRATION_POLICY.md`. Reviews: `docs/ai/OPENTERMINAL_REFERENCE_REVIEW_2026-10-16.md`,
`docs/ai/NAUTILUS_TRADER_REFERENCE_REVIEW_2026-10-16.md`, `docs/ai/BOPS_CAPABILITY_MAP_2026-10-16.md`.
Nothing in this section is authorized work. Each item exists so that a later pass does not have to
rediscover the measurement, and each names what would have to be true before it may start.

### REF-01 — NautilusTrader simulation worker for one existing accounting/replay defect — **BLOCKED**

* **Location:** `/home/user/refs/nautilus_trader` @ `5b88254a689a3f87bb538a576d4c03f1277ca78c`; proposed
  home is a separate environment, with typed jobs only through `ai/tools/bus.py` + `ai/job_runner_client.py`.
* **Defect it would repair:** one current paper/replay accounting defect (candidate: fill/balance and
  position-transition reconciliation on the Replay path), compared against an independent engine rather
  than against a second reading of the same code.
* **Reproduction / what was measured:** the pinned `python/pyproject.toml` declares `version = "2.0.0rc8"`,
  `requires-python = ">=3.13,<3.15"`, `license = "LGPL-3.0-only"`; `crates/backtest/src/engine.rs` and
  `result.rs` exist and `MIGRATION_V2.md` warns that v1/v2 share an import name with different APIs. This
  environment has **Python 3.11.2 only** (`/usr/bin/python3.11`), so no install is possible here, and v1
  is not a substitute.
* **Blocker:** a separate Python 3.13–3.14 interpreter and a separate environment; plus verification that
  a wheel exists for it with a recorded hash and platform (a source manifest version is not proof of a
  published artifact). HOPEFX's interpreter must not change for this.
* **Acceptance checks:** published artifact + hash verified; the hand-computed fixture (initial balance →
  entry → quote move → partial close → full close) run through both engines; normalized event sequences
  and economic results compared with stated tolerances and a reproducibility hash; `XAUUSD` confirmed to
  mean the intended spot/CFD contract; HOPEFX UI updates and restart recovery proven separately.
* **Next action:** when an interpreter is available, verify the artifact, then write the fixture test
  before touching any integration. No live execution client, no broker credentials, no engine replacement.

### REF-02 — OpenTerminal-derived market-research capability with a freshness envelope — **deferred**

* **Location:** `docs/ai/OPENTERMINAL_REFERENCE_REVIEW_2026-10-16.md` crosswalk; the typed tool would live
  with the other hub tools and be registered through the table in `ai/departments/__init__.py`.
* **Gap:** macro research is reachable by API (`/api/data-layer/macro`) but not as a typed agent tool
  returning the provenance envelope (policy R-3/R-4).
* **Blocker:** none technical; it is new capability and the freeze defers it. It would also need an
  entitlement decision (R-7) before any third-party feed is relied on.
* **Acceptance checks:** validated arguments, configured destination, bounded requests with rate limits,
  retries, total deadline and cancellation; audit id recorded; an outage visible in agent output and UI;
  an unknown timestamp reported as unknown.

### REF-03 — Durable per-feed provider health — **deferred**

* **Location:** `docs/ai/OPENTERMINAL_REFERENCE_REVIEW_2026-10-16.md`; OpenTerminal's
  `server/src/providers/registry.ts` keeps latency/failure statistics in process memory.
* **Gap:** a per-feed, durable latency/failure surface was not established on this branch; in-process
  statistics reset on restart and would be misleading if surfaced as-is.
* **Acceptance checks:** durability across restart, honest "unknown" before a feed has been observed, and
  a UI that distinguishes a provider outage from an empty result.

### REF-04 — Screener, heatmap, options and insider research panes — **deferred**

* **Location:** crosswalk in `docs/ai/OPENTERMINAL_REFERENCE_REVIEW_2026-10-16.md`.
* **Measured gap:** HOPEFX's live route surface has **no** `/api/**` route matching `screener`, `heatmap`,
  `options` or `insider` (measured against `GET /openapi.json` on the running stack).
* **Blocker:** a data entitlement for each (R-7); nothing may be built on an indicative proxy presented
  as execution-grade (R-6).
* **Acceptance checks:** an entitled source, the R-3 envelope, and a page that states its provenance.

### REF-06 — ManimGX render worker for an existing visual requirement — **BLOCKED (and not yet justified)**

**Location.** Assessment: `docs/ai/MANIMGX_REFERENCE_REVIEW_2026-10-16.md`. Pin:
`cfd33af5aa7cc0d6aa7dfe13919744e2124629dc` (v0.1.1). Policy: R-15..R-18 in
`docs/ai/REFERENCE_INTEGRATION_POLICY.md`.

**Defect / gap.** HOPEFX explains trading events with charts, tables and records, not with rendered
animation. That is not currently a defect: no open acceptance item needs animation to be correct.

**Reproduction of the blockers (measured, not assumed).** `pip install manimgx` cannot succeed here:
PyPI publishes only `cp313-abi3` wheels and the sdist declares `Requires-Python >=3.13`, while this
environment provides **3.11.2** — the same blocker as REF-01. Separately, the official documentation
site (`manimgx.academa.ai`, including `llms.txt`) is outside the reviewing sandbox's egress allowlist.

**Blocker.** A Python 3.13+ interpreter in a **separate** environment (never HOPEFX's own), plus an
existing visual acceptance requirement worth the ~26 MB browser payload and the WebGPU feature checks.

**Acceptance checks if it is ever unblocked.** Renders from reviewed templates only; every label read
from a recorded trace with run ID, dataset hash and replay/snapshot status; playback mutates nothing;
silent rendering works without any third-party credential; the artifact's notices recorded before
distribution; tenant isolation and cancellation proven through the job runner like any other job.

**Next action.** None under the feature freeze. Re-read the review and the pin before any work starts;
do not install it into the HOPEFX interpreter.

### REF-07 — APEX-UI composition for the AI Hub, and the operational-workspace page standard — **AUTHORIZED, NOT BUILT**

**Recorded:** 2026-10-16, on the owner's instruction (*"most pages in the user interface are write-up … I
want operational working-space pages … and I don't want five pages packed up inside one page"*, with
APEX-UI named as the AI Hub's visual direction).

**Location / what it is:** `docs/audit/APEX_UI_AI_HUB_COMPOSITION_DIRECTIVE_2026-10-16.md` (the instruction),
`docs/ai/APEX_UI_REFERENCE_REVIEW_2026-10-16.md` (the evidence), rules **R-19..R-23** in
`docs/ai/REFERENCE_INTEGRATION_POLICY.md`. Reference pinned at
`a8732fad1078a809cadfa810cb0d89cf4445dbed` (MIT; unverified commit signature).

**Current state — authorization is not implementation:** nothing of the composition is built. HOPEFX installs
no `three`, `@react-three/fiber` or `@react-three/postprocessing`; React itself is already the compatible
`19.2.6`. The reference's two 21st.dev community components carry **placeholder** upstream URLs in its own
`CREDITS.md`, so the composition is re-implemented rather than copied (R-21) and no attribution is invented.

**Page-level work under the same directive (started and measured):** the operating-page census
(`audit-2026-10/browser/drilldown.mjs` + `browser/score-drilldown.py`). Baseline: 59 of 151 clicks left the
page without saying so, 32 stayed and did nothing. After the dashboard repair (`60ded4a5f`): 12 undeclared of
51, 6 declared, dashboard 7→1 undeclared with 4 answered in place. **Next unblocked items** are the routes the
census names: `/nuclear` (5 undeclared, two dead timeframe controls), `/geopolitical` (4 undeclared, two dead
controls), then the pages with 3.

**Acceptance checks (none met yet):** isolated prototype with labelled fixtures per the repository's prototype
rule → one real workflow end to end (request → delegation → streamed progress → result panel → cancel/fail/
reconnect/restore) → descriptive cards replaced by operational inspectors → keyboard/screen-reader and real
device pass → measurements reported separately from targets.

**Blocker:** none technical for the page repairs. The composition itself is gated by R-23 (prototype first,
owner review before it replaces a production surface).

### REF-05 — Bops-informed takeover/handback protocol for long-running workers — **deferred**

* **Location:** `docs/ai/BOPS_CAPABILITY_MAP_2026-10-16.md` (BP-02/BP-10).
* **Constraint:** Bops is FSL-1.1-ALv2 (competing-product/service restrictions). Behaviour is
  reimplemented independently; no restricted implementation is copied (policy table + R-13).
* **Acceptance checks:** observe/pause/takeover/resume with agent input locked during human ownership,
  disconnect/reconnect and stale-session handling, and no competing orchestration stack.
