# HOPEFX UI/design audit — resumption state

**Audited commit:** `801245bb84a695d850ecb7affb9c93cce1810181` (`main`, PR #384 "hardening-p0")
**Date of measurements below:** 2026-10-12, Africa/Lagos
**Session branch / tip at the last commit:** `arena/ba94b376-hopefx-ai-trading` — history that survives:
`801245b → 445f5a8 → 7fbb709 → e743063 → 7eee903 → b166dc9` and later audit commits on top. Anything
that was committed **locally and never pushed is gone** — the sandbox re-cloned the repository once and
took the working tree back to `801245b` with the audit outputs still on disk as untracked files. Push
every checkpoint; the recovery recipe is in §5b.
**Status:** IN PROGRESS — `FINDINGS.md` now carries F-31…F-46 and MC-1…MC-11, every claim traceable to a
committed artefact. The click-sweep (`browser/drilldown.mjs` → `drilldown/drilldown.json` →
`analyze-drilldown.py` → `drilldown/SUMMARY.md`) is the open measurement: it is **resumable per route**
and checkpoints after every page.

> **SUPERSEDED 2026-10-15 — read §0 first.** Everything above this line describes the 2026-10-12
> position (branch name, register scope, tip SHA, open measurement). §0 below is the verified
> current state, measured 2026-10-15 at `a1e4036` in a fresh Arena sandbox. Sections 1–6b are
> kept as history, with their original dates.

---

## 0. Current state — 2026-10-15 checkpoint (session handover)

Measured 2026-10-15 (UTC) in a fresh Arena sandbox. Every figure in this section was re-verified
on that date against the working tree, the remote, or a live instrument — commands and results in
§0.7. Nothing here is copied forward from the 2026-10-12/13 sections without re-checking.

### 0.1 Instructions, approved scope, restrictions

- **Programme instruction (owner, 2026-10-13, still standing):** findings are FIXED, not only
  reported (§6 below). Fixes land on the session branch with report and fix kept distinguishable;
  no fix is claimed without an injected defect that proves the control can fail, or a measurement.
  Audit output lives under `audit-2026-10/` and is committed and pushed every checkpoint so a
  sandbox reset cannot destroy it (owner instruction of 2026-10-12, §1 below).
- **This checkpoint's instruction (owner, 2026-10-15):** preserve the work before the chat's
  context limit — inspect tree/untracked/unpushed state, fetch the remote branch without
  overwriting local work, add this dated current-state section, reconcile it with recent commits,
  `FINDINGS.md` and `IMPLEMENTATION-BACKLOG.md`, regenerate `REMAINING.md` **through its script**
  (never by hand), stage intended files explicitly, run required checks, commit and push to the
  session's Arena branch, verify the checkpoint on the remote. Preserve unfinished work without
  pretending it is complete.
- **Restrictions (unchanged, enforced today):** no merge to main, no deploy, no live/real-money
  trading, no model retrain or promotion, no weakening of safety controls, no redesign of approved
  UI, no bypassing gates (`--no-verify` never used), no force-push, no discarding changes, no
  overwriting newer remote work.

### 0.2 Branch and remote topology — changed since §1; read before any git operation

- **The session branch changed name.** The prior branch `arena/ba94b376-hopefx-ai-trading` still
  exists on origin at `a1e4036` (fetched explicitly 2026-10-15; tip verified identical to local
  HEAD). The current Arena session works on **`arena/340fc2bc-hopefx-ai-trading`**, created at the
  same commit `a1e4036`; this checkpoint is committed and pushed **there**, and the session pushes
  to no other branch. Successor: continue on `arena/340fc2bc-hopefx-ai-trading`.
- **No unpushed or unfinished work existed before this checkpoint.** Working tree clean at
  `a1e4036`, no untracked files, no ignored-but-important local artifacts (fresh clone), local
  HEAD == remote `ba94b376` tip. Everything from prior sessions is on the remote.
- **The clone is shallow.** Both tips were shallow boundaries at clone time; `git merge-base`
  reports "no common ancestor" until you deepen. `git fetch --deepen 120 origin` (safe, run today)
  restored the arena-side history: **135 commits** from the fork, oldest `445f5a8` (2026-10-12
  15:35) to newest `a1e4036` (2026-10-15 04:36). Merge-base with `origin/main` is `801245b` — the
  audited commit named in the header.
- **`origin/main` = `83e76bb`, 2 commits ahead of the fork** (`941e967` unify canonical quotes /
  provider fallbacks; `83e76bb` document guarded ML retraining). The arena branch has **not**
  merged or rebased onto them; reconciling with main is an owner decision, not done here.
- **SHA hygiene:** the chain `8f39c4d → d82b93e → … → 034c6db` cited in §1 does **not** exist on
  any reachable ref — those SHAs were superseded by the §5b rebase recovery. The authoritative
  list is `git log --oneline origin/main..HEAD` after deepening. Verify any historical SHA with
  `git cat-file -e` before citing it. The chain that **is** reachable starts
  `801245b → 445f5a8 → 7fbb709 → e743063 → 7eee903 → b166dc9` as §1's header said.
- The repo's only open PR is **#385** (`codex/scale-concurrency-20261013`) — not this
  programme's; leave it alone.

### 0.3 Completed work and commit references (reconciled with the registers)

Register state (live `GET /review/summary.json`, re-read after the same-day F-149/F-150 landing):
**94 index rows · 85 done · 7 confirmed · 2 open · 0 awaiting**; the register carries
**F-31…F-150** and **MC-1…MC-21**. (The `a1e4036`-era read was 92 · 83 · F-…F-148 · MC-…MC-20;
the deltas are rows 91–92 (F-149, F-150) and the MC-21 entry `ddf2a15` added without touching
the preamble, which this checkpoint corrected.)
`REMAINING.md` (regenerated today, byte-identical to the committed file) lists the 9 unclosed rows
and the 21 backlog sections with no FIXED marker — that file, not this section, is the live list.

Most recent commits (newest first; full detail in each message and in
`IMPLEMENTATION-BACKLOG.md` §"2026-10-15 continuation" / §"2026-10-15 verified continuation"):

| commit | what it closed | evidence |
|---|---|---|
| `a1e4036` (2026-10-15 04:36) | vendored private braces runtime (`frontend/vendor/braces/lib/**`) tracked despite the global `lib/` gitignore; regression added | `tests/unit/test_private_dependency_survives_checkout.py` — re-run today, 1 passed |
| `ddf2a15` (04:34) | F-144 (selector-parser 7.1.6, private braces `3.0.3-hopefx.1` patch with hashes + upstream tests, dashboard brace-expansion 5.0.12), F-45 (pool-owner-loop reads, uncapped public aggregates), F-145 (stale chat context), F-146 (audit-error false greens), F-147 (multidict/oauthlib/werkzeug security pins), F-148 (staged-file/worktree bypass) | `audit-2026-10/evidence/f144-*.json`, `f146-audit-error-control.json`, `f147-python-security-refresh.json`, `f148-*.json`, `f45-public-{before,after}-owner-fix.json`; verification counts in the commit message (frontend 271 files / 4 410 tests; 787 + 109 + 77 focused backend/dependency/review cases — run in the prior sandbox, **not** re-run today) |
| `b98d95b` (02:06) | F-41/F-143 trade blotter operable without broadening close scope | `evidence/f143-controls.json`, `f41-trade-*.json`, `trade-blotter-{light,dark}.json` |
| `587c0d1` | F-141/F-142 real pre-trade limits, breach listening restored, dashboard drill-through proven | `evidence/trade-preflight-{light,dark}.json`, `f187-drill-through-injections.json` |
| `13453e7` | F-140 build stamp on screen; dashboard visual pass finished | commit message + prior evidence frames |
| `b2e01d8`, `f55e256`, `9dfaec1` | F-139 landing command strip + sortable blotter; landing draws; refusal is not a zero | evidence frames in `b2e01d8`/`f55e256` |
| `1297c45` | F-137 + MC-19/MC-20 leaderboard ranks from the durable store; route inventory stopped inventing a defect | register rows + `routes.tsv` regeneration notes |
| `67f1ca3` | F-131…F-136 (page reading fields its API never sent, flag with two defaults, refusal reported as fault, fill path) | register rows |

Earlier waves — the colour campaign (F-103…F-127, censuses in `evidence/README.md`), WP-01…WP-13,
F-46/F-33 closures — are all in `git log origin/main..HEAD` and reconciled in the backlog's
evidence manifest (§5) and plain-spoken unfinished list (§6).

Post-checkpoint continuation the same day: `d10da016` landed this §0, and the branch-tip commit
then executed the **F-149** repo-wide lint-gate remediation and, when the installed commit gate
surfaced a second pre-existing failure, the **F-150** package-register reconciliation — §0.5.5
and §0.5.8 record both as resolved, and every register number in this §0 is the post-F-149/F-150
read. A further continuation session (branch `arena/340fc2bc-hopefx-ai-trading`, on top of
`9a8626e0`) then received the **F-111 owner ruling** — the dark subtrees follow the theme — and
executed the full theme-token migration of the chart-bot subtree, the command-centre panel
family and the hub hull: §0.5.9 records it as resolved, the ratchet banked **568 → 456 literals /
87 → 76 files** (which also banks the §0.5.6 unbanked literal), and the live register now reads
**94 rows · 86 done · 7 confirmed · 1 open · 0 awaiting**. Evidence:
`evidence/f111-theme-token-migration.json`.

The same continuation session then received **all four outstanding owner rulings** (2026-10-15,
second ask): WP-10 saved views **GO**; the DENSITY-CANNOT-REACH spacing resolved by **new
ultra-exact role tokens** (nothing moves at the default tier; the owner keeps a veto over
individual tier values); F-150's residual **staged yes** (inventory the pre-existing branch CI
failures and fix or quarantine them before widening `tests.yml` to `arena/**`); and the fix queue
**F-34 → F-50 → F-35 → F-37** (then F-79, F-41/F-40, F-36). **WP-10 was executed the same day**:
the UI half — picker, save modal, column configuration and the counts-rule rendering on the orders
blotter — landed to the traversed prototype's own copy and rules, verified by 12 new jsdom cases
plus the pinned bounded-page contract 3/3, and proven live end-to-end against the running backend
(9/9 server groups; 5/5 counts-rule groups over a seeded 8-trade book, including the prototype's
exact `0 / 0 / 8` 0-match scene) with a real redis-server standing in for the sandbox's absent one
so the fail-closed revocation path ran for real. §0.5.10 records it as resolved; the backlog
section is marked **FIXED 2026-10-15**. Evidence: `evidence/wp10-saved-views-ui.json`.

### 0.4 The exact task at this checkpoint

- **The checkpoint itself was the only task underway.** At the start of this session the working
  tree was clean at `a1e4036`: no unfinished edits, no unpushed commits, no partial merge, no
  in-flight instrument runs. The prior engineering task (dependency-chain remediation + private
  runtime tracking) was **completed and pushed** as `ddf2a15` + `a1e4036`.
- Files affected by this checkpoint: `audit-2026-10/HANDOVER.md` (this §0) and
  `audit-2026-10/REMAINING.md` (regenerated through `build_remaining.py`; output was
  **byte-identical** to the committed file, so it carries no diff — the regeneration is recorded
  as a check in §0.7, not as a change).
- There is **no half-finished code anywhere**. Do not go looking for one; the open work is the
  backlog in §0.5, not an interrupted edit.

### 0.5 Outstanding defects, blockers, pending decisions

1. **8 register rows not closed** (live register 94 · 86 · 7 · 1 · 0) — F-79 (open workstream: the
   unreferenced write routes are measured, not yet behaviour-audited) and seven `confirmed` rows
   with an owner-set queue order: **F-34 — landed §0.13 → F-50 — landed §0.16 and §0.17 → F-35 →
   F-37**, then F-79, F-41/F-40, F-36.
   Details and Class cells: `REMAINING.md` fix-list. (F-111 closed 2026-10-15 — §0.5.9.)
2. **20 backlog sections with no FIXED marker** (`REMAINING.md` lists them) — each is
   built-and-unverdicted, approved-and-unbuilt, or an owed reconciliation. (WP-10 took the marker
   2026-10-15 — §0.5.10.)
3. **Owner decisions outstanding** (never take these unilaterally): biometric authorization — four
   scoping questions asked and skipped, design committed and unbuilt until answered (re-present on
   request); `origin/main`'s 2 unreconciled commits (a non-destructive review may be prepared; the
   merge-vs-defer decision is the owner's); individual spacing-token tier values (veto retained —
   present them with the token proposal). **Ruled 2026-10-15:** WP-10 (GO — executed, §0.5.10);
   DENSITY spacing approach (new ultra-exact role tokens); F-150 `tests.yml` widening (staged yes —
   inventory and fix/quarantine pre-existing branch CI failures first; still unanswered: hook
   enforcement beyond bootstrap).
4. **Six upstream-unfixed advisory pairs** (chromadb / ecdsa / nltk lineage) remain explicit
   implementation work — carried in F-147 and the backlog's 2026-10-15 section; no policy pass or
   local npm patch clears them.
5. **RESOLVED the same day — F-149 (register row 91).** The 113-error state recorded here at the
   checkpoint (69 `audit-2026-10/` instruments, 43 `tests/`, 1 `deployments/`, zero production
   packages, identical under ruff 0.16.0 and 0.17.0) was remediated at the branch tip:
   `ruff.toml` gained a scoped, rationale-written `"audit-2026-10/**" = ["PLR2004", "S108"]`
   ignore (instrument literals are the measurements; `/tmp` is the §6b census workspace — no
   production path gained an ignore); 44 safe autofixes were kept; **2 were reverted after
   hunk-by-hunk review** — ruff's own "safe" PLR1736 rewrite aliased `lines[i]`, which the first
   pattern pass rewrites in place inside the frozen F-126 codemod — and replaced with three
   justified noqas; 31 manual behaviour-preserving edits closed the rest. `ruff check .` →
   **0 errors under both versions**; py_compile 41/41; the 25 touched test files pass **394 / 1
   skipped**. Evidence: `evidence/f149-ruff-gate-remediation.json` (counts script-derived). The
   standing lesson: the file-scoped hook's green never proves the repo-wide gate's green —
   re-measure `ruff check .` after any bulk landing before trusting it.
6. **NEW today (minor) — unbanked ratchet progress.** `scripts/frontend_colour_ratchet.py --check`
   passes but reports **567 literals vs the banked 568**: one literal of progress is unbanked.
   Banking (`--adopt`) changes `docs/FRONTEND_COLOUR_DEBT.json` and would move `REMAINING.md`'s
   quoted figure — deliberately left for the next frontend fix session, not done inside a
   docs-only checkpoint.
7. **Old §4 items:** F-46 and F-33 references there are closed (`36fe30d`, `6f4655d`); items tied
   to the dead 2026-10-12 sandbox environment are moot. Still standing: the **unit-suite
   denominator** (a complete full-suite pytest run has never finished in any session — timed out
   at 42 % on 2026-10-12; not run today either), the never-covered areas (physical devices,
   endpoint-level authz beyond UI paths, load, i18n, a11y beyond contrast, credentialed pages),
   and the standing rule: **no claim of "all bugs found" is made**.
8. **RESOLVED the same day — F-150 (register row 92).** The F-149 commit's hook run triggered
   `gate_package_ownership.py`, which failed with **25 violations / 9 import edges / 16 files** —
   all pre-existing (reproduced on a pristine-`d10da016` worktree; blamed to 9 commits across the
   saved-views, superadmin-store, operative-layer and review-surface waves). It stayed invisible
   because the hook's file-pattern skips docs-only commits, hooks are opt-in per clone (`ddf2a15`
   landed 10 gated files ungated), and `tests.yml`'s push branches exclude `arena/**`. No
   `forbidden_importers` wall was violated. Repair: the nine edges RECORDED in
   `package_register.toml` with file:line justifications in the register's own comment style
   (0 forbidden-field lines changed, diff-proven); gate exits 0, its 6-test suite passes,
   gate-evidence 43/43 and doc-metrics 0-drift hold. Recording is not endorsement — any edge can
   be vetoed by reverting its register line. **Owner residuals, deliberately not taken:** widening
   `tests.yml` to run the gate on `arena/**` (an infra decision that would also light up other
   pre-existing CI failures on the branch), and per-clone hook installation. Evidence:
   `evidence/f150-package-register-drift.json`.
9. **RESOLVED in a post-checkpoint continuation session — F-111 (FINDINGS row 58), which also
   banks item 6.** The owner ruled: light theme light throughout, the dark subtrees FOLLOW THE
   THEME (the declared-dark-palette option was declined), nothing deleted. Executed: the
   chart-bot palette tables (`design-tokens.ts` COLORS+SHADOWS, `types/nuclear.ts` ladders) now
   emit theme tokens/alpha triplets; a new `resolvePaint()` in `lib/tokenColor.ts` resolves those
   to concrete colours at every canvas call site (`CoreChart`, `NuclearCandleChart`,
   `NuclearEquityPanel` — a chart-library option object paints `var()` as transparent black) with
   13 new `-rgb` triplet fallbacks, all verified declared in both `index.css` theme blocks; those
   three canvases repaint on theme flip (`theme` in every painting effect's deps). The nuclear
   panels, `GeopoliticalPanel`, `AIOverlays`, `SignalFeed`, the command-centre panel family
   (`AIIntelligence`, `VisualIntelligenceWorkspaces`) and the hub hull (`SurfaceView`) follow the
   theme. A live regression surfaced en route and was fixed: `SignalFeed`'s buy/sell buttons went
   green-on-green when their palette roles tokenised — re-inked to the F-109 on-colour pattern.
   Both bidirectional pin registries were retired in the same change (10 `theme_literals` entries,
   4 `dark_grounds_map.json` pins — a pin that outlives its literal fails its gate by design).
   Ratchet adopted **456 literals / 76 files** (from 568/87; 12 files hit zero and left the
   record; the new resolve_paint test enters with 13 fixture literals, precedent
   `theme_literals.test.ts` at 35). Closure contrast is COMPUTED from token values, honestly
   labelled — no headless browser in the sandbox; the computation reproduces the row's recorded
   browser measurements (1.10:1, 2.85:1 vs 2.86:1). Evidence:
   `evidence/f111-theme-token-migration.json`; FINDINGS row 58 now `**FIXED 2026-10-15**`; live
   register 94 · 86 · 7 · 1 · 0. Landing the commit then hit the `frontend-size-ratchet` hook on
   **pre-existing drift** (reproduced identical on a pristine-HEAD worktree): `PositionsTable`
   36→54, `Backtest` 0→3, `Dashboard` 26→27 — spacing literals landed ungated by earlier waves
   (`b98d95b` F-41 blotter, `9dfaec1`, `587c0d1`/`13453e7` dashboard passes), invisible because
   hooks are opt-in per clone (the F-150 finding); this was the first frontend commit in a clone
   with hooks installed. The codemod reports 0 convertible sites tree-wide (the ultra pass
   already ran; spacing is documented as a per-site owner decision, and no spacing token equals
   10/12px at the default tier). **Owner ruling (2026-10-15): bank the baseline with recorded
   rationale, and hand-convert Dashboard's provable-DOM sites.** 10 fontSize sites (10/11/12px)
   became `--fs-micro`/`--fs-label`/`--fs-body` — byte-identical at the default-stamped ultra
   tier, each key usage-traced to JSX style attributes only (two are declared-but-unconsumed:
   converted, not deleted); Dashboard 27→17; the 8 Dashboard-rendering test files pass 236/236.
   `--adopt` banked **1287 sizes / 97 files** (from a 1275 baseline via 1297), `--check` exit 0;
   the rationale is recorded in the DENSITY-CANNOT-REACH correction-register entry (source-edited
   in `scripts/correction_register.py`, `--write` regenerated, `--check` agrees) — banking landed
   debt is not new permission: the spacing-token decision stays OPEN under that entry. (It has
   since been RULED — new ultra-exact role tokens, §0.3 preamble; the work is queued, not done.)
10. **RESOLVED the same day — WP-10 saved views, UI half (backlog workstream; the owner's verdict
    was the last gate).** Verdict **GO** received 2026-10-15 and executed the same day, to the
    traversed prototype's own copy and rules. Landed: `frontend/src/lib/savedViews.ts` (typed
    client; `classifySavedViewError` maps the four named refusals — 409 `revision_conflict`, 400
    `invalid_saved_view`, 503 `saved_view_store_unavailable`, 404 not-mine-not-absent — onto
    distinct sentences); `frontend/src/components/SavedViewsBar.tsx` (picker with "(no saved
    view)" and defaults marked; save modal that keeps a refused save open and prints the server's
    message; column configuration over the canonical seven, canonical order enforced on emit;
    manage list with revision shown, default toggles via PATCH with the read revision, two-step
    delete; store-down prints ABSENCE, never an empty picker; Escape closes modals with focus back
    on the opener; the default view auto-applies once on first load); `frontend/src/pages/Orders.tsx`
    (symbol+side filters join the status tabs as query parameters — an unfiltered read still sends
    exactly `{limit, offset}`; the counts line prints the response's own three numbers, `N shown ·
    M match this scope · T in the account`, and "count not measured" while in flight, failed or
    scope-less — never a zero; 0-match names the account total and offers the way back and is not
    the empty-account sentence; the applied row renders the server's echo, not local state; the
    table renders exactly the selected canonical columns plus a permanent actions cell — the
    prototype's blotter carries no Type/Filled columns, those cells live behind Inspect).
    Verified: new 12-case jsdom suite + pinned `orders_truthful_state` 3/3 + a11y ledger green
    with the two new files carrying **zero** eslint violations (five found during the work were
    fixed, not ledgered); full frontend suite **4429/4429** on the re-run; tsc clean; vite build
    clean; size ratchet **1287/97 == baseline**; colour ratchet **456/76 == baseline**; backend
    suites re-run here **43 passed**. Live end-to-end against the running backend: the sandbox had
    no redis-server and the revocation path fails closed by design, so a REAL redis-server
    (redislite's bundled binary, pip-installed into the local venv only) was started at
    127.0.0.1:6379 with `requirepass` from `.env` — the live run exercised the real fail-closed
    path rather than bypassing it. **9/9** server groups (empty list; create-reads-back;
    `orders?view=` echoing scope+filters with count == own rows ≤ total ≤ book; explicit `side`
    riding alongside the view; foreign id 404-not-403 on BOTH routes; stale revision a named 409;
    invalid value a 400; another resource's view refused, not reinterpreted; delete then 404) and
    **5/5** counts-rule groups over 8 trades seeded under the account's real UUID (`count(2) <
    total(8) == book(8)` under `limit=2`; symbol view `3/3 < 8` with every rendered row in scope;
    the prototype's exact `0 / 0 / 8` 0-match scene against a non-empty book). Backlog section
    marked **FIXED 2026-10-15**; `REMAINING.md` regenerated through `build_remaining.py` (21→20
    open sections, 82→80 lines, `--check` matches); the WP-10 decisions bullet retired and the
    F-150/DENSITY bullets rewritten to their ruled state. Evidence:
    `evidence/wp10-saved-views-ui.json`. Not run: browser instruments over the REAL page (no
    headless Chromium; the prototype's traversal remains the browser-side evidence).

### 0.6 Important decisions, failed approaches, traps (additions to §3b/§6b, which still apply)

- **`build_remaining.py --check` requires the backend up on :8000.** The "running app's own
  counts" row is read live; with the app down it renders "not read" and `--check` reports *stale*
  even when the file matches every other source — observed today (first `--check` failed while the
  app was mid-startup; after startup the regeneration was byte-identical and `--check` passed).
  Boot first (§0.8), then check/regenerate.
- **Fresh-sandbox venv trap: `ed25519-blake2b` cannot build.** No `Python.h` (python3-dev absent,
  no apt egress in the Arena sandbox). It is only a transitive dependency of `hdwallet` (a pure
  wheel). Workaround used today: install `requirements-ci.txt` with the `hdwallet` line filtered
  out, then `pip install --no-deps "hdwallet>=3.6.1,<4.0.0"`. Anything needing real ed25519 key
  operations will skip or fail — nothing today needed it; `tests/unit/test_crypto_deposit_addresses_are_real.py`
  imports hdwallet and may now exercise paths that need the missing C extension.
- **`APP_ENV=development` boot auto-runs `scripts/bootstrap_dev.py`**: writes `.env` (gitignored),
  seeds superadmin/admin/trader into SQLite `hopefx.db`, **installs the git hooks** (pre-commit +
  commit-msg), and builds the frontend into `static/` (vite 8.1.0, green today). All artifacts are
  gitignored; the tree stayed clean. Know this happens — the commit gate in this sandbox is live
  because bootstrap installed it.
- **Shallow-clone trap:** ancestry claims (`merge-base`, "commit missing") are wrong until
  `git fetch --deepen`. See §0.2.
- **The global `lib/` gitignore rule silently ate a vendored runtime** (`frontend/vendor/braces/lib/`
  left out of `ddf2a15`); caught by a tracked-file check and fixed in `a1e4036` with the narrow
  `!frontend/vendor/braces/lib/**` exception plus a git-archive regression. Lesson now encoded in
  that test: "committed" means **in the index of a fresh checkout**, validated through
  `git archive`, never a warm working copy.
- **Commit-message gate:** `deployment/change_records.py` has no tier entry for `audit-2026-10/`,
  so commits touching it are `unknown`-tier and **must carry an `Expected-Effect:` trailer**
  (advisory-WARN by default, but include it always — every recent commit does).
- Failed approaches already recorded and still true: the digit-stripping drill-down detector
  (§3, F-29), the one-palette-for-three-themes parser and whole-document counters (§3b), the
  22-page/64-click superseded run, census files quoted across builds (§6b), `/tmp` as an evidence
  store (§1).

### 0.7 Checks actually run for this checkpoint (2026-10-15) — and checks NOT run

Run today, in the sandbox, venv `python` on PATH, `PYTHONPATH=.`:

| check | command | result |
|---|---|---|
| live register counts | `curl -s http://127.0.0.1:8000/review/summary.json` | `findings 92 · done 83 · confirmed 7 · open 2 · awaiting 0` — agrees with `REMAINING.md` |
| REMAINING.md regeneration | `python audit-2026-10/build_remaining.py` then `--check` | wrote 81 lines, **byte-identical** to the committed file; `--check` → "matches its sources" |
| doc figures | `python scripts/doc_metrics.py --check` | 13 living documents · 40 stated figures · **0 drifted** |
| colour ratchet | `python scripts/frontend_colour_ratchet.py --check` | pass — 567 literals / 87 files vs baseline 568 (unbanked progress, §0.5.6) |
| gate evidence | `python scripts/gate_evidence.py --check` | **43 gates · 43 proven able to fail · 0 unproven** |
| backlog report | `python scripts/backlog_report.py` | 233/233 spec capabilities live, evidence resolves; 24 flagged no-caller rows (a screen, not a verdict); 343 docs registered / 196 without owner / 0 stale refs |
| private-runtime regression | `python -m pytest tests/unit/test_private_dependency_survives_checkout.py -q` | **1 passed** (1.13 s) |
| repo-wide lint | `ruff check .` (0.17.0 and 0.16.0) | **113 pre-existing errors** — §0.5.5; none in files this checkpoint touches |
| changed-file hooks | `pre-commit run --files audit-2026-10/HANDOVER.md` | see the checkpoint commit's own record; detect-secrets excludes `.md` by config |
| commit gate | `git commit` with installed hooks, **no `--no-verify`** | ran at commit time (pre-commit + commit-msg/change-record) |
| repo-wide lint gate — F-149, run at the tip tree | `ruff check .` under `.venv` 0.17.0 **and** hook-pinned 0.16.0 | **0 errors each** (was 113 across 44 files at `a1e4036`/`d10da016`); evidence JSON counts script-derived |
| py_compile — F-149 | `python -m py_compile` on all 41 changed `.py` files | 0 failures |
| touched test files — F-149 | pytest on the 25 touched test files, `APP_ENV=test`, ephemeral secret, `--timeout=300` | **394 passed, 1 skipped in 42.49 s** pre-normalisation |
| post-format re-verification — F-149 | ruff-format normalised 33 touched files, then: `ruff check .` ×2 versions, py_compile ×41, pytest on the touched tests + the new deploy-verifier suite (27 files) | ruff **0 errors** under 0.16.0 and 0.17.0; py_compile clean; **412 passed, 1 skipped in 64.31 s** (394 + the 18 new) |
| deploy verifier coverage — F-149 | `tests/unit/test_deploy_frontend_verifier_fails_on_each_surface.py` (new, 18 tests over every failure branch) + the 2 pre-existing suites under `--cov` | `deployments/verify_frontend_surfaces.py`: **67.13 % → 100 %**; 44 passed; coverage gate satisfied by tests, not exclusions |
| two-reader control — post-F-149/F-150 | pytest `test_remaining_list_matches_the_register.py` + `test_review_surfaces_are_served_in_the_app.py` | **35 passed**; parser and live `/review/summary.json` both read **94 rows · 85 done · 7 confirmed · 2 open · 0 awaiting** |
| package-ownership gate — F-150 | `scripts/ci/gate_package_ownership.py` before (pristine-HEAD worktree) and after the register reconciliation; pytest `test_package_ownership_gate.py` | before: **exit 1, 25 violations / 9 edges / 16 files**; after: **exit 0** with 0 `forbidden_importers` field lines changed; **6 passed** |
| backlog reconcilers — post-F-149 | pytest backlog-report ×2 + correction-register-gate; `scripts/backlog_report.py` | **52 passed** (the gate test alone takes ~7 min); report exit 0 — 12/12 constitution names resolve, 304 titles, 0 missing |
| doc metrics / gate evidence — post-F-149 | `scripts/doc_metrics.py --check`; `scripts/gate_evidence.py --check` | **13 docs · 40 figures · 0 drifted**; **43 gates · 43 proven able to fail · 0 unproven** |
| REMAINING regeneration — F-149/F-150 | `build_remaining.py` then `--check`, backend live on :8000 | regenerated to **94 rows / 85 fixed / 9 not closed** with the app-count line moved; `--check` then byte-identical |
| colour ratchet — post-F-149 | `scripts/frontend_colour_ratchet.py --check` | **exit 0** — 567 literals vs baseline 568; banking still deferred (§0.5.6), no frontend change in F-149 |
| F-111 session — typecheck | `npx tsc --noEmit` (frontend) | **clean** after two `string \| undefined` guards in `resolvePaint` |
| F-111 session — full frontend suite | `npx vitest run src/test src/features/chart-bot` | first run **4 416 passed / 1 failed** — the failure was `theme_token_sweep`'s stale-pin check naming exactly the 4 `dark_grounds_map.json` pins the migration retired; after the pin removal the targeted re-run of the 9 theme/colour gates passed **67/67**, and the definitive full-suite re-run's counts are recorded in the F-111 commit message |
| F-111 session — production build | `npx vite build` | **exit 0**, sw precache 112 entries |
| F-111 session — ratchet banked | `scripts/frontend_colour_ratchet.py --adopt` then `--check` after deleting the 12 zero-literal rows from `docs/FRONTEND_COLOUR_DEBT.json` | **456 literals / 76 files == baseline, exit 0** (banks §0.5.6) |
| F-111 session — resolvePaint regression test | `npx vitest run` on the new `resolve_paint_resolves_canvas_values.test.ts` + the two token_color suites | **14/14 passed** |
| F-111 session — live register | `curl -s http://127.0.0.1:8000/review/summary.json` after the FINDINGS row-58 edit | **94 findings · 86 done · 7 confirmed · 1 open · 0 awaiting** (the 1 open is F-79) |
| F-111 session — triplet declaration control | script over `frontend/src/index.css` theme blocks | all 13 `-rgb` triplets resolvePaint falls back to are declared in BOTH the dark `:root` and the light `:root[data-theme="light"]` blocks |
| F-111 session — size ratchet (pre-existing drift the commit gate surfaced) | pristine-HEAD worktree `frontend_size_ratchet.py --check`; then owner ruling: hand-conversion of Dashboard's 10 provable-DOM fontSize sites + `--adopt` + `--check` | pristine HEAD fails identically (PositionsTable 36→54, Backtest 0→3, Dashboard 26→27) → pre-existing, ungated landings; after: **1287 sizes / 97 files == baseline, exit 0**; Dashboard tsc clean + 236/236 across the 8 test files that render it |
| F-111 session — correction register | `correction_register.py --write` then `--check`; `ruff check` + `ruff format --check` on the edited source | **105 findings · document agrees**; lint/format clean |
| WP-10 session — targeted UI suites | `npx vitest run` on the new `wp10_saved_views_on_the_orders_blotter.test.tsx` + pinned `orders_truthful_state.test.tsx` + `a11y_debt_is_accurate.test.ts` | **19/19 passed** (12 new + 3 pinned + 4 ledger) |
| WP-10 session — full frontend suite | `npx vitest run` (273 files) | first run **4428/4429** — the a11y ledger gate naming the two new files (5 `control-has-associated-label`); violations fixed (aria-labels; empty actions `th` → sr-only "Actions"), not ledgered; re-run **4429/4429 passed** (548 s) |
| WP-10 session — typecheck + production build | `npx tsc --noEmit`; `npm run build` | both **clean**; outDir `../static` (backend serves it from disk — the :8000 preview carries the new UI without a restart) |
| WP-10 session — backend suites re-run | `pytest tests/unit/test_saved_views_are_scoped_and_counted.py tests/unit/test_review_surfaces_are_served_in_the_app.py -q` | **43 passed** in this environment (the AuthenticationError log line is the fail-closed revocation test exercising its own path) |
| WP-10 session — live end-to-end | two stdlib-python scripts against :8000, two fresh local dev accounts, real redis-server (redislite binary) at 127.0.0.1:6379 with requirepass from `.env`; `scripts/seed_demo_trades.py --user-id <real uuid> --trades 8` for the counts-rule leg | **9/9** server-contract groups + **5/5** counts-rule groups (incl. `count(2)<total(8)==book(8)` and the `0 / 0 / 8` 0-match scene); proof views deleted afterwards; no credential recorded in any artifact |
| WP-10 session — ratchets and doc gates | `frontend_size_ratchet.py --check`; `frontend_colour_ratchet.py --check`; `frontend_emoji_ratchet.py --check`; `correction_register.py --check`; `doc_metrics.py` | **1287/97 == baseline**; **456/76 == baseline**; exit 0; **document agrees**; **0 drifted** (pre-REMAINING-regeneration read) |
| WP-10 session — REMAINING | `PYTHONPATH=. python audit-2026-10/build_remaining.py` then `--check`, backend live on :8000 | **80 lines** (was 82); WP-10 out of the open list (**20** sections); decisions bullets at their ruled state; `--check` → "matches its sources"; ruff format/check clean on the edited generator |

**Explicitly NOT run today** (state this honestly in any report): the full pytest suite (the
prior full-verification figures — frontend 271 files / 4 410 tests, 787 + 109 + 77 focused backend
cases — are `ddf2a15`'s, executed in the prior sandbox); frontend `vitest`/`tsc`/`eslint` (the
vite production build ran green via bootstrap, tests did not); `pre-commit run --all-files` (its
coverage gate would pytest every production module — hours; the file-scoped hooks plus the
installed commit gate ran instead); every browser instrument (dark census, click sweep, pixel
pass, narrow viewports — all still open per `REMAINING.md`; the headless-Chromium harness
`/tmp/al2023` libs and `browser/node_modules` do not exist in this sandbox); Redis-backed suites
(at the §0.7 WP-10 rows a real redis-server — redislite's bundled binary — became available and
the live e2e exercised the fail-closed revocation path through it, but the Redis-backed test
suites themselves were still not run; earlier today there was no `redis-server` at all —
fallbacks only, kill-switch latch check logged non-fatal).

### 0.8 Environment as rebuilt today (local-only artifacts; no secrets committed)

```bash
cd /home/user/HOPEFX-AI-TRADING
# 1. venv (the ed25519-blake2b workaround from §0.6 — no Python.h in this image)
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip setuptools wheel
grep -v -i "^hdwallet" requirements-ci.txt > /tmp/requirements-ci-nohdwallet.txt
.venv/bin/python -m pip install -r /tmp/requirements-ci-nohdwallet.txt
.venv/bin/python -m pip install --no-deps "hdwallet>=3.6.1,<4.0.0"
.venv/bin/python -m pip install "pre-commit>=4.1.0,<5.0.0"
# 2. deepen the shallow clone BEFORE any ancestry claim (§0.2)
git fetch --deepen 120 origin
git fetch origin arena/ba94b376-hopefx-ai-trading   # prior branch tip check
# 3. backend — bootstrap runs automatically, seeds users, installs git hooks, builds static/
export PATH="$PWD/.venv/bin:$PATH" PYTHONPATH="$PWD"
export SECURITY_JWT_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"  # ephemeral, never tracked
APP_ENV=development RATE_LIMIT_DEFAULT_ENABLED=false \
  .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8000
# 4. only with the app up: regenerate/check REMAINING.md (§0.6 trap)
python audit-2026-10/build_remaining.py --check
```

Local-only artifacts now on disk, **all gitignored, none to be committed**: `.env` (dev seed
credentials — never copy into tracked files or chat), `hopefx.db`, `logs/`, `static/` (today's
vite build), `frontend/node_modules/`, `.venv/`, `.git/hooks/{pre-commit,commit-msg}` (installed
by bootstrap — keep them; committing without them would bypass the mandated gate). Redis: none at
session start; for the WP-10 live e2e a real redis-server (redislite's bundled binary, pip-installed
into `.venv` only, `redislite` added to NO requirements file) was started at 127.0.0.1:6379 with
`requirepass` taken from `.env` — its data file is `/tmp/redislite-wp10.db`, untracked, and the
password was never printed or recorded.

**Redis is required for the browser proofs, not only for the WP-10 e2e.** The revocation store is
what `/api/auth/me` and `/api/auth/refresh` consult; with it down they answer **503**, the client
then receives a definitive 401 on the retry and signs out, and every proof that signs in and
navigates lands on `/login`. Start it from the venv, with the password from the generated `.env`
(read at start, never echoed):

```bash
cd /home/user/HOPEFX-AI-TRADING
PW=$(grep -E '^REDIS_PASSWORD=' .env | cut -d= -f2-)
.venv/lib/python3.11/site-packages/redislite/bin/redis-server \
  --port 6379 --bind 127.0.0.1 --requirepass "$PW" --save '' --appendonly no
``` Also local-only: two throwaway dev accounts
(`wp10.e2e.{a,b}@hopefx.local`, `scripts/create_admin.py`) whose credentials live in `/tmp` only,
and 8 demo trades seeded under account A's UUID by `scripts/seed_demo_trades.py` (the proof views
created during the e2e were deleted; the seeded trades remain in the local dev DB). Kill switch:
env override `0` — not armed; no trading path was exercised. The generated `SECURITY_JWT_SECRET`
lived only in the server process environment.

### 0.9 The precise next action for the successor

1. **Verify this checkpoint landed:** `git ls-remote origin arena/340fc2bc-hopefx-ai-trading` must
   show the checkpoint commit whose parent is `a1e4036` (the SHA is in the push record / Arena
   session; it is deliberately not written inside its own commit). Continue on that branch; do not
   push to `arena/ba94b376-hopefx-ai-trading` or `main`.
2. **Rebuild the environment** exactly as §0.8 (including the deepen and the hdwallet workaround),
   then re-run the §0.7 check battery as the baseline — each is minutes, not hours.
3. **Pick the next work from `REMAINING.md`**, not from memory. The owner's queue (ruled
   2026-10-15): first the **DENSITY-CANNOT-REACH spacing tokens** — new ultra-exact role tokens
   whose ultra-tier values equal the landed literals (nothing moves at the default tier), convert
   the ~21 blotter/Backtest sites, shrink the size ratchet; present the proposed tier values with
   the change (the owner retains a per-value veto). Then the **F-150 staged residual** — inventory
   the pre-existing branch CI failures, fix or quarantine, and only then widen `tests.yml` to
   `arena/**`. Then the fix queue **F-34 → F-50 → F-35 → F-37** (each: reproduce → regression
   test → repair → verify the user flow), then F-79, F-41/F-40, F-36. **F-111 is CLOSED**
   (§0.5.9) and **WP-10 is CLOSED** (verdict GO executed — §0.5.10); **biometric scoping,
   origin/main reconciliation and the spacing tier-value veto remain owner decisions — ask, do
   not choose.**
4. The ruff state (§0.5.5) was triaged and resolved the same day as **F-149**, the
   package-register drift as **F-150** (§0.5.8), and **F-111 plus the ratchet banking (§0.5.6)
   were resolved in the continuation session (§0.5.9)** — the repo-wide lint gate is green under
   both ruff versions, the ownership gate exits 0, and the colour debt stands banked at 456/76.
   Still outstanding: the F-150 residual, ruled **staged yes** 2026-10-15 — the inventory and
   fix/quarantine pass comes before the `tests.yml` widening; hook enforcement beyond bootstrap
   remains unanswered.
5. If a sandbox reset happens mid-session, §5b's recovery recipe still applies — with the branch
   name updated to `arena/340fc2bc-hopefx-ai-trading` and the shallow-clone note from §0.2.
6. Standing exclusions: no merge, no deploy, no retrain/promote, no live trading, no weakened
   safety controls, no approved-UI redesign; `origin/main`'s 2 newer commits stay unreconciled
   until the owner decides.

### 0.10 2026-10-16 checkpoint — the AI hub is routed, and its control plane is real

Owner directive D ("the AI hub face is just a picture — make it real", then "everything *bops* can do,
the AI must do too") governs this round. The first pass retired the theatre on the hub's face
(`ee014153`, `018a4e3e`): every figure is now MEASURED with a source and an age, HONESTLY ABSENT with a
reason, or LOCAL CONFIG labelled as browser-local. This checkpoint makes the hub a **place to work**
rather than one page.

**What landed (one commit, on `arena/340fc2bc-hopefx-ai-trading`)**

- **The megapage is split** into `frontend/src/pages/intelligence/`: `console.tsx` (shared core — truth
  helpers, `text()`/`countOf()`, atoms, evidence chips with real predicates, saved views, required
  controls, the session chart, `ConsoleProvider`), `ConsoleChrome.tsx` (toolbar, grouped rail, source
  strip, chips, saved views, dialogs), `workspaceRoutes.tsx`, and nineteen workspace modules.
  `AIIntelligence.tsx` is a ~70-line composition root. **Nothing was deleted**; the workspace bodies
  moved line for line, and the chip exports the safety tests import are re-exported from the same path.
- **Nineteen real routes.** Console state — instrument, direction, timeframe, evidence chips — lives in
  `ConsoleProvider`, is mirrored into the URL, and therefore **every console state is a deep link**:
  `/intelligence` (Overview, an index route) plus `ask`, `signals`, `model-health`, `agents`,
  `strategy-lab`, `markets`, `replay`, `visualizations`, `hologram`, `vision`, `risk`, `operations`, and
  the five new control-plane workspaces below. The rail groups them `Console | Research | Control plane |
  Governance` and marks exactly one entry `aria-current`.
- **Five new control-plane workspaces**, built on endpoints that already answer, all five rendered live
  and read end to end:
  - **Capabilities** — 233 registered · 233/233 verified · `233 / 0 / 0` live/staged/planned ·
    **2555 routed capabilities, 1484 read · 1071 write, 135 areas** · catalogue version 1, 49 tools
    registered · **0 invokable** (read-only for every role) · readiness split honestly: **7 proven
    reachable, named one by one** (`workspace.nl_commands`, `agents.orchestrator`,
    `vision.source_selection`, `ui.schema_driven_panels`, `ui.layout_engine`, `ui.accessibility`,
    `legacy.cognitive_stream`), **226 UNKNOWN** · 0 invalid vectors · quorum kinds `repair`, `upgrade`.
  - **Tools** — 6 offered with their real descriptions (`assistant.platform_status`,
    `assistant.recent_incidents`, `data_ops.feed_health`, `platform_engineering.check_broken_imports`,
    `system_ops.service_health`, `voice_interface.voice_status`), 48 withheld **each with the server's
    reason**, including `markets_execution.place_order` / `cancel_order` at LIVE_TRADING tier: *"not in
    the read-only AI Core allowlist; invoking it needs a durable human approval bound to the exact
    invocation, which this surface does not collect"*.
  - **Jobs** — the bounded job console. Job types come from the runner's own catalog. With the runner
    undeployed the page prints its refusal **verbatim** (*"AI job runner is not configured"*) and offers
    no job type rather than a plausible-looking one; no shell, no model-written code, no client-side job
    list pretending to be the gateway's.
  - **Memory** — five tiers with the server's stated limits (50/200/500/500/500) and retention contract
    (`long term` = "approved facts only; written through an approval, never directly"), long-term writes
    as proposals behind approve/reject, and **forgetting alone** in its own panel behind id + reason +
    the typed word `FORGET`.
  - **Usage** — scope PLATFORM, `$0.00` spent against a `$10.00` per-operator ceiling and `$60.00`
    global, the call ledger (3 served calls, prompts as SHA-256 digests, latency/cost/tokens,
    `in_memory_ring_buffer`, `permission_granted`), per-operator spend, and the response cache.

**Defects found while verifying, and fixed in the same commit**

1. `ReferenceError: Cannot access 'chips' before initialization` — `ConsoleProvider`'s chips state
   initializer referenced the module constant it shadows. The console died into the error boundary on the
   **one** code path that validated anything: a deep link carrying `?chips=…`. Fixed by splitting
   `EVIDENCE_CHIPS` from the state binding (`chips` stays exported for render-only callers).
2. **The console root rendered an empty frame** — the nineteen workspaces had no index route, so
   `/intelligence` matched chrome and nothing else. It renders the Overview workspace now.
3. **The live page sweep could not see the console root at all**: its extractor matched only
   self-closing `<Route … />`, so the layout route that *is* the page was silently unswept. It matches
   both shapes now, and the sweep auto-picked the five new routes.
4. `/ai-core/capabilities/readiness` returns `invalid_vectors` as an **empty object**, not `0`; rendering
   it as a child crashed the whole Capabilities workspace into the error boundary. Fixed with `text()` /
   `countOf()` in the console core — one defensive helper so the next foreign payload cannot take a page
   down — and the same class was checked across the other four new workspaces.
5. `areas` in the app catalogue is a list of **names**; deriving counts by position printed `0` beside
   all 135 areas. The count is now grouped from the capability rows themselves.

**Checks actually run (2026-10-16, this checkpoint)**

- `npx tsc --noEmit -p tsconfig.json` → **0 errors**.
- `npx vitest run` (full suite) → **4463 passed | 17 skipped | 0 failed** (283 files, ~10 min).
- `LIVE_SWEEP=1 npx vitest run src/test/ai_command_center_operates_live.test.tsx` → **12/12 passed**,
  including the **19-route walk** (each route its own URL, exactly one `aria-current` rail entry, the
  instrument an operator picked survives navigation) and the **deep-link restore**
  (`?symbol=GBPUSD&direction=SELL&chips=Direction,Confidence` → that exact console state).
- `LIVE_SWEEP=1 npx vitest run src/test/page_sweep_live.test.tsx` → **124 routes: 118 OK + 6 PARAM_404,
  0 CRASH, 0 HTTP_FAIL**, all **19 console routes** included (`logs/page_sweep_report.json`).
- `pytest` over the six frontend gate suites (`size`, `colour`, `emoji`, `page_shell`,
  `data_reachability`, `remaining_list_matches_the_register`) → **108 passed**;
  `scripts/gate_evidence.py --check` → 43 gates, 43 proven able to fail.
- **Re-run on the exact state that is committed** (after the Operations-workspace icon change): `tsc`
  clean, full `vitest run` green, and the live console battery (console live + route gates + AI-surface
  banners) **26/26 passed**, including the 19-route walk.
- Against a **live backend on :8000** with a superadmin token (honest sandbox state: no model provider
  is reachable — `providers_reachable: []`, `usable_legs: 0` — so the hub says so instead of answering).

**Two more gates the split set off, fixed at the root rather than by widening a baseline**

- **`scripts/frontend_data_reachability.py` reported AuditProgress.tsx — a page that fetches
  `/review/summary.json` — as reaching no data at all.** Its string scanner did not know about regex
  literals, so the backtick inside a one-line `replace` regex opened a template literal that swallowed the
  remaining 12 KB of the file as string body, hiding the `fetch(` below it. Regex literals are now
  blanked before the string pass (length-preserving, same-line, character classes honoured, division
  untouched), two regression tests pin the defect and the non-regression, and the measurement now
  reports **86 routed · 83 wired · 3 static**, exactly the three pages a human has confirmed are static
  by design. This was a red gate in the repository before this checkpoint, not a consequence of it.
- **Emoji-as-icons and the page-shell ratchet.** The Operations workspace had moved three outcome
  glyphs (✓ ✗ ⏱) into a new file, where the emoji ratchet correctly refused them: an emoji cannot
  inherit `currentColor`, ignores hover/disabled/theme, and a screen reader reads it aloud. They are
  Lucide `Check`/`X`/`Timer` with the three outcomes named as text now (baseline back to 0 emoji across
  the tree). `workspaceRoutes.tsx` — the console's route table, which the router mounts as the element
  of every `/intelligence/*` child route, inside the PageShell its parent route already renders — is
  recorded in the gate's EXEMPT set with that reasoning, instead of the baseline being raised (which the
  ratchet itself forbids).

**Two instrument lessons (both now in the code, not the prose)**

- The sweep exceeded the API's own default rate limit (`GLOBAL_DEFAULT_RATE`, 120/min per caller token)
  on its 124-route run and reported 75 pages as `HTTP_FAIL` on 429s alone. It now classifies that case
  as **RATE_LIMITED**, counts it in the report, and names the documented recipe (`RATE_LIMIT_DEFAULT_ENABLED=false`,
  as `core/middleware.py` already advises for browser-driven checks). The default limiter was disabled
  **for that run only**; the per-endpoint limiter on auth was verified still refusals-producing (8/8
  `401`) and a 150-request burst produced **0** 429s.
- A page whose only failed request is status 0 may simply have been cut off by the sweep's settle window
  on a cold backend (measured: `/billing/subscription` returns **200 at 1415 ms** warm). The sweep now
  **re-visits** such a page once with a longer window instead of reporting a phantom wiring failure.

**Second slice of the same round — the lifecycle and the trust surface**

Two more workspaces, both built on endpoints that already answer and both read live end to end:

- **Action lifecycle** (`/intelligence/actions`) — the blueprint's ONE path from "the AI noticed
  something" to "something changed": draft → policy check → approval → execution → reconciliation, with
  each proposal's reason, prepared change, rollback plan, quorum wait and checkpoints on the record.
  It runs the server's own **validation** and renders the six named checks as a checklist
  (`secrets_redacted`, `live_trading_disabled`, `rollback_checkpoint_planned`, `checkpoint_present`,
  `human_approval_present`, `eval_gate_passed`), and it **does not execute and does not approve** —
  execution needs an approval bound to the exact invocation and that decision belongs to the approval
  matrix, not to the console displaying the request. Verified live: the queue's observation row was
  validated and the server's refusal came back verbatim — *"This is an observation, not a change: there
  is nothing to validate. Decide it or dismiss it."*
- **Evals & trust** (`/intelligence/evals`) — the promotion gate (`no_eval_report`, target canary —
  printed as a refusal, not an empty chart), **calibration** (minimum sample 20; no rate is published
  below it, for anyone; the process-local store is named as such), the **depth ladder** with the
  server's invariant quoted, defensive review tasks with their `durable:false` flag, and the
  **presentation boundary** (browser speech yes, cloud TTS/STT no, autoplay no, haptics opt-in, avatar
  local-assets-only with no biometric likeness — *"presentation only; no background action"*).

The console is now **21 workspaces on 21 literal routes**, and the live battery grew to **14 tests in
that file** including two new end-to-end ones: the validate interaction with its "never offers to
approve or execute" assertion, and the trust surface against `/ai-core/evals`, `/ai-core/self/calibration`
and `/ai-core/self/depths`.

**Not verified / still open:** the AI hub's answer path cannot be exercised end to end in this sandbox
because **no model provider is reachable** (`/ai-core/chain`: all three reasoning legs `reachable:false`);
the job console has never run a job because the bounded runner is a separate service that is not deployed
here; the `ai-usage`/`ai-notifications` surfaces remain unwired to the rail; and owner decisions still
outstanding are unchanged — biometric scoping, `origin/main`'s two unreconciled commits, and the spacing
tier-value veto.

### 0.11 2026-10-16 checkpoint (second) — a job carries the identity of the code that will run it

The Jobs console printed `kit:unstated`. That was not a rendering bug: the platform
could accept a backtest request, sign it and hand it to the runner without being able
to say which kit would run it, which reviewed version of that kit it was, or which
file it would read. `dataset_ref` was the literal string `"approved_local_snapshot"`
— one value, matching no file on disk, checkable against nothing. This implements the
blueprint's §11.3 identity tuple, §11.5 approved snapshots and §11.7 reviewed,
versioned, testable kits.

**What landed (one commit, on `arena/340fc2bc-hopefx-ai-trading`, parent `3eb10b4`)**

- **Two generated registries.** `scripts/build_approved_snapshots.py` measures the
  bytes of `data/*.csv` and writes `execution-kits/datasets/approved-snapshots.json`
  (6 snapshots: sha256, rows, first/last row, derived-or-raw, and for the derived one
  its parent's digest); `scripts/build_kit_catalog.py` hashes
  `execution-kits/kits/*/contract.json` and writes
  `execution-kits/catalog/approved-kits.json` (6 kits × `v0.1.0`, `dispatch=approved`,
  `run=release_pending`, `handler_digest:null`, `security_review:"pending"`). Both take
  `--check`, and RC=1 was proven on a mutated contract. No digest is typed by hand:
  the measurement cross-checks against the repository's own record —
  `data/XAUUSD_40Y_clamped.provenance.json` names its parent and that parent's sha256,
  and the registry's independent measurement of the same file agrees.
- **The registries are declared, not guessed.** The registry names the DEFAULT snapshot
  and states the rule that chose it (raw history before a derived reconstruction, then
  the most rows, then the latest last row), so the choice is reviewable instead of
  hidden in a request handler.
- **`ai/hub/kit_verifier.py`** — control-plane code that opens no socket, imports no
  HTTP client and names no runner endpoint, so "verification happens before dispatch"
  is a property of what the module can do rather than of call order. Fifteen named
  reasons cover the blueprint's nine refusal classes. Three facts genuinely cannot be
  checked yet — the reviewed handler digest, the security review state, the pinned
  source revision — because the `execution-kits` repository and its release pipeline do
  not exist; they are reported as named UNVERIFIED items and keep `runnable` false while
  `allowed` stays true. One badge for both would have been the honest-looking lie.
- **One verify function for both doors.** `verify_and_pin()` is called by the HTTP route
  and by `devices/execution.py`'s device path. `RunnerClient.submit()` additionally
  refuses any request carrying no verified manifest, whatever built it — a structural
  check, and it does not claim to be cryptographic: the runner re-verifies the signed
  payload against its own catalog.
- **The wire-block rule, which is load-bearing.** `RunnerJobRequest` is one flat model,
  so `profile`/`years`/`runs` reach EVERY handler; a kit contract finer than the wire
  would refuse submissions the wire permits. Every contract now declares the whole
  block its job type may receive, marking the ones it ignores (`consumed:false`), while
  `dataset_ref`/`strategy_ref` stay kit-specific — they are the inputs a job READS, and
  a test-suite manifest naming a gold-price snapshot would be a false record.
- **The console shows two badges per kit** (`APPROVED` for dispatch and
  `RUN: RELEASE PENDING` for the run), with the comment that a single green tick would
  be a claim the deployment cannot support.

**Verified live on this tree** (`:8000`, superadmin token)

- `GET /api/ai-core/jobs/kits` → 200, `count:6`, `read_errors:[]`.
- A clean dry run pins `backtest@v0.1.0` with the contract digest and the resolved
  snapshot with its measured digest.
- A tampered kit digit → **409** with `execution_kit_sha256_mismatch` and the message
  *"Nothing was sent to the runner"*, plus the four named UNVERIFIED items.
- `environment:"live"` → **409** `environment_not_permitted`; a `requested_by` that is
  not the signed-in operator → **403**; a clean submission passes verification and then
  reports the runner honestly: **503** *"AI job runner is not configured"*.
- `GET /api/ai-core/jobs/catalog` → 503 while the runner is undeployed, which is the
  only state this deployment has ever been in.

**Checks actually run for this checkpoint**

- `pytest` on the slice's own battery (kit identity, ai-core jobs, external-runner
  disabled, operative execution, capability registry, layer rollups, tool surface, doc
  metrics) → **226 passed, 9 skipped**, of which the new
  `tests/unit/test_a_job_carries_a_reviewed_kit_identity.py` is 71.
- `pytest` + coverage for the two modules the gate flagged → `api/ai_core_jobs.py`
  **65% → 98.61%**, `ai/job_runner_client.py` **75% → 98.04%**; `devices/dispatch.py`
  88%, `devices/execution.py` 86%, `ai/policy/roles.py` 100% (three earlier readings
  were TIMEOUTs under CPU contention, not measurements).
- `npx tsc --noEmit` → 0 errors; full `npx vitest run` → **284 files, 4467 passed,
  24 skipped, 0 failed**.
- `pre_commit run --files <the changed files>` → every hook passes except the coverage
  gate, which the tests above then cleared (see below for the one deliberate miss).
- Full route sweep against the live backend → **120 OK + 6 PARAM_404** of 126, all 21
  console routes rendered.
- Capability registry → **240 rows, 240 resolve, 0 discrepancies**, with the seven
  `kits.*` rows (section "K") pointing at the new module and its consumers.

**Found while measuring, and not this slice's to fix**

1. `tests/integration/test_auth_flow.py` fails **9/36** in a clean worktree at the
   parent commit `3eb10b4`, and passes **45/45** in the same tree with `REDIS_URL`
   exported. The mechanism is the fail-closed token-revocation store: the test process
   cannot reach Redis, so every authenticated call is refused 503. Environmental, not a
   regression, and not a pass either.
2. `tests/system/test_env_consistency.py::test_extended_files_env_vars_declared_in_env_example`
   — `WS_BROADCASTER_STOP_TIMEOUT_S` is read at `api/ws_live.py:1798` and is absent from
   `.env.example` at the parent commit too.
3. **A red gate nobody had run.** `scripts/frontend_drilldown_ratchet.py --check` exits
   **1** on `3eb10b4`, naming seven workspaces the megapage split created
   (Capabilities, Evals, Usage display-only; Agents, Markets, Overview, Tools thin). No
   pytest file invokes the script and no pre-commit hook lists it, while its siblings
   (colour, size, page-shell, emoji) have both. It has therefore never run in any gate.
   **This is the next commit**, together with the wiring that stops it recurring.
4. `pre-commit run --all-files` is **not** clean, and staging-only runs never said so:
   one pre-existing `F841` at `tests/unit/test_ma_crossover_fires_on_real_history.py:162`,
   and `ruff-format` would rewrite 102 files (plus ~80 whitespace/line-ending fixes).
   That run did modify those files; the 181 not part of this change were restored from
   HEAD before staging. For the F-150 residual inventory: "the gates are green" is true
   for staged files and false for `--all-files`.

**One line deliberately left uncovered:** `RunnerJobRequest.payload()`'s no-manifest
fallback. `submit()` refuses a request without a verified manifest, so that branch is
unreachable in production; it is measured and reported rather than quietly deleted, and
the module is at 98% regardless.

**Not verified / still open:** the runner is undeployed, so no job has ever run — the
slice proves the control plane's decision, not the runner's; the sixth kit (an
orthogonal data-integrity check) is proposed but not written, because a kit is a
reviewed artefact and inventing one is not the same as reviewing one; channel gateway
surface and connected-data assistant (blueprint slices 3 and 2's second half) remain
unbuilt; owner decisions outstanding are unchanged — biometric scoping, `origin/main`'s
two unreconciled commits, and the spacing tier-value veto.

---

### 0.12 2026-10-16 checkpoint (third) — the seven workspaces drill down, and the gate that says so can refuse

§0.11 item 3 is closed. On the parent commit `d930106` the drill-down ratchet exited
**1** naming seven workspaces the megapage split had just created, and nothing in the
repository reached it: no pytest file invoked the script, no pre-commit hook listed it.
All seven were made genuinely drillable, and the baseline file is **still `{}`** — it was
empty, so `--adopt` would have converted a zero contract into a record of debt nobody
decided to take, and the diff would have looked like housekeeping.

**The debt, as measured on `3eb10b4`** (the seven files, before the fix)

    display-only | 6 list(s)             | workspaces/CapabilitiesWorkspace.tsx
    display-only | 3 list(s)             | workspaces/EvalsWorkspace.tsx
    display-only | 3 list(s)             | workspaces/UsageWorkspace.tsx
    thin         | 5 lists, 1 affordance | workspaces/MarketsWorkspace.tsx
    thin         | 5 lists, 1 affordance | workspaces/ToolsWorkspace.tsx
    thin         | 2 lists, 1 affordance | workspaces/AgentsWorkspace.tsx
    thin         | 2 lists, 1 affordance | workspaces/OverviewWorkspace.tsx

**One affordance, shared, so seven pages do not each invent one**

`console.tsx` now exports three atoms beside the existing `Metric`:
`useSelection` (per-list selection state, so a second row replaces the first while
different lists stay open at once), `DetailRow` (a real `<button>` carrying
`aria-expanded` — Enter and Space work because it is a button, not a styled div) and
`DetailPanel` (a `role="region"` labelled with the record's title, a `<dl>` of measured
name/value facts, the prose nothing else fits, and a Close control). What each page
opens: Agents — a roster row into the teammate's full declared record, a run row into
what it was asked and by whom; Overview — a layer into the routes and readiness it is
made of, an open question into where it came from; Markets — an instrument into the
contract facts read from `SymbolSpec` (pip, lot, min/max, margin rate), a position into
its own address and P&L; Usage — a call into every field including ordered attempt
digests, an operator into spend against ceiling with headroom; Tools — offered **and**
withheld rows into the whole declared record, and for a withheld tool what would have to
change; Capabilities — discrepancy, proven-reachable capability, area (into the rows its
count is made of), quorum kind and tier; Evals — calibration agent into rate, samples
and the minimum-sample floor, depth-ladder rung into the invariant it carries, review
task into every field.

**The gate had three defects, each now a refusal rather than a paragraph**

1. **Prose read as code (F255, fourth occurrence).** Both counts were raw
   `text.count(".map(")` / `re.findall("onClick")` over the whole file, so a comment
   cleared a display-only page. Falsified against the pre-repair script: a display-only
   page plus the single line `// TODO: add an onClick here so the row opens the
   instrument` — no element, no handler, no behaviour change — measured as **not debt**
   before, and as display-only after. The pages most likely to carry that TODO are the
   ones still display-only, so the injection inverted the control exactly where it
   mattered. Both counts now run over code with comments and string literals blanked;
   the other direction is pinned too (a comment naming `.map(` no longer invents a list).
2. **A blind scan read as a clean tree.** A glob that matched nothing printed
   `0 display-only, 0 thin` and exited 0. It raises now.
3. **`--adopt` had no "may only fall".** It banked whatever it measured, so the file's
   own rule was documentation. It now refuses a key the committed baseline never carried
   (leaving the file byte-identical; `--force` is the deliberate widening), and
   `--check` refuses an entry whose file no longer has the debt ("delete its line") —
   an entry describing nothing is how a ratchet stops being one.

**Wiring, and the behaviour a static gate cannot see**

- pre-commit hook `frontend-drilldown-ratchet`, reading the whole tree
  (`pass_filenames: false`): the delete-the-line rule cannot be evaluated from a staged
  subset.
- `tests/unit/test_frontend_drilldown_ratchet.py` — **16 tests**: the three refusals
  above against throwaway trees, the prose injections, the `--adopt`/`--check` CLI paths
  (a refused adopt leaves the baseline byte-identical), a real-tree floor (>100 files
  walked, at least one rendering a list, committed baseline equal to the measurement in
  both directions), and a test asserting the hook itself — that it exists, runs
  `--check`, is scoped to the three directories the script scans.
- `frontend/src/test/drilldown_opens_the_record.test.tsx` — **9 tests** that render
  Capabilities against a seeded cache and CLICK: each of the five row kinds opens the
  region carrying its facts, a second row in one list replaces the first, two different
  lists stay open together, and Close restores `aria-expanded`. This exists because the
  ratchet counts an `onClick` string and cannot tell a live affordance from a dead one.
- `docs/GATE_EVIDENCE.toml` gains the row (falsification + refusal list), so
  `gate_evidence.py` reports **44 gates · 44 proven · 0 unproven** (was 43/43), and
  `doc_metrics.py --refresh` rewrote the six statements of that count in
  `docs/ai/MASTER_OUTSTANDING.md` (12 figures, no prose). Nothing hand-edited.

**Checks actually run for this checkpoint** (all on this tree, commit `aaa64a0`, parent
`d930106`, pushed to `arena/340fc2bc-hopefx-ai-trading`)

- `scripts/frontend_drilldown_ratchet.py --check` → `0 display-only, 0 thin`, RC=0
  (RC=1 with the seven files before).
- `npx tsc --noEmit` → RC=0 (the two type errors introduced while writing Markets — a
  `boolean | null` and a fabricated `SymbolSpec.exchange` — were fixed by reading the
  interface, not by casting).
- `pytest tests/unit/test_frontend_drilldown_ratchet.py` → 16 passed.
- `vitest run` on the console/kit-identity/core files together → 34 passed, 5 skipped
  (the live-gated ones); the new drill-down file alone → 9 passed.
- `pytest tests/unit/test_doc_metrics.py tests/unit/test_gate_evidence.py
  tests/unit/test_gate_evidence_ledger_survives_regeneration.py
  tests/unit/test_frontend_drilldown_ratchet.py` → 96 passed, 9 skipped (doc_metrics was
  5 failed before the ledger row and the refresh, and that failure was the gate doing
  its job: the gate count had changed).
- `LIVE_SWEEP=1 npx vitest run src/test/ai_command_center_operates_live.test.tsx` →
  **14 passed** against the running backend (`/ready` 200), including *"renders every
  console workspace on its own route"* (11.7 s), which visits `/intelligence/agents`,
  `/intelligence/markets`, `/intelligence/capabilities`, `/intelligence/tools`,
  `/intelligence/usage` and `/intelligence/evals` and asserts each prints its own
  workspace. So the seven pages converted in this round were re-rendered with LIVE data,
  not only under the seeded fixture the click test uses.
- Sibling frontend gates unmoved: size 1231/96, colour 425/74, emoji 0/0, page-shell
  73 of 74, light palette 135 in 33, data reachability unchanged.
- `pre_commit run --files <the 14 changed paths>` → **RC=0**, every hook, including the
  new one; `gate_evidence.py --check`, `doc_metrics.py --check` and `build_remaining.py`
  all clean afterwards, tree clean.
- Not run to completion: the **full** pytest suite. Three attempts now — the first two
  died with the sandbox (79% and 0%), and the third was started for this checkpoint and
  was still running at 4% with no failures when §0.12 was written
  (`-q -p no:randomly`, log `/tmp/pytest-full2.txt`). This checkpoint's evidence is the
  batteries above, and the last COMPLETED full run remains the one recorded in §0.11.
  Say so rather than implying otherwise.

**Two traps found while doing it**

1. `scripts/gate_evidence.py --generate` reorders the ledger and **drops its
   hand-written header comment** (the `evidence` grammar). The human `note`/`injected`
   fields DO survive — verified by probing `generate()` against a copy: 130 of 130
   entries retained, zero `injected` differences, 102,916 → 101,762 bytes, the whole
   diff being that header plus reordering. Add a row by hand, or restore the header
   afterwards; do not commit the reorder as if it were the change.
2. The static gate's boundary is real and worth stating plainly: it counts `onClick`
   occurrences, so `<DetailRow onClick={() => {}}>` would satisfy it. That is why the
   pages converted in this round are also clicked in a rendered test, and why the other
   six are covered by the ratchet and `tsc` only — this round's claim is exactly that
   wide.

**Next action for the successor.** The kit slice (§0.11) and the drill-down remediation
are both committed and pushed; the queue in §0.5 is unchanged — spacing tokens → F-150
staged residual → F-34 → F-50 → F-35 → F-37 → F-79 → F-41/F-40 → F-36 — with the
blueprint's remaining slices (channel gateway surface, connected-data assistant) and
`origin/main`'s two unreconciled commits still waiting on the owner.

---

### 0.13 2026-10-16 checkpoint (fourth) — the readiness probe and the startup gate agree (F-34)

The owner-ordered fix queue's head, and the reason it was worth re-measuring before repairing.

**The finding changed when it was measured.** F-34 was recorded 2026-10-12 as *"15 s post-boot 503 ·
warm-up only · affects availability windows, not correctness"*, with the proposed correction being to
**document** the window. Measured on this instance first, probe and a gated route sampled together
every 2 s (`t+` from process start):

    t+6..11s   /api/health/ready 503 ready=false   /api/portfolio/summary 503
    t+13..27s  /api/health/ready 200 ready=true    /api/portfolio/summary 503   <- the defect
    t+29s      /api/health/ready 200 ready=true    /api/portfolio/summary 401

The window is 29 s here, not 15 — and its length is not the finding. For **sixteen seconds the
readiness probe told probes, load balancers and first-load browser sessions the service was READY
while `StartupGateMiddleware` refused every gated route with 503.** `/api/health` is deliberately in
the gate's always-allow list so a probe can answer during startup, which is exactly why its answer
has to be honest. `api/health.py::readiness()` consulted twelve components and none of them was the
flag the gate enforces.

**What landed**

- `_startup_component()` is now the first critical component of every readiness answer, reading
  `core.app_state.initialized` — the same flag the gate reads, failing closed when it cannot be read
  exactly as the gate does when `app.state.app_state` is absent. The probe now answers `503`
  `ready:false` with `failed_critical:["startup"]` for the whole window, then flips with the gate.
- `DEPLOYMENT.md` documents what both readiness endpoints mean (the k8s `/health/ready` probe and the
  API's `/api/health/ready`), both measured sequences, and the operator rule: key on the body, not on
  the first 200. The 2026-10-12 half of the proposed correction is done too.
- `core/startup_factories.py`'s auto-rollback predicate no longer claims to be the probe. It is the
  breaker/lockdown proxy and stays **indifferent to startup state** — a test pins that, because
  rolling feature flags back at every boot is not a degradation response.

**Falsified against the pre-repair code, then verified live after it**

One probe (`audit-2026-10/probe_readiness_vs_startup_gate.py`) drives the real health router and the
real gate in one app with every other component stubbed healthy, so nothing but startup state can
move the answer — and it runs identically in both code states:

    PRE-REPAIR  probe -> 200 ready=True failed_critical=[]            gated -> 503   DISAGREEMENT
    REPAIRED    probe -> 503 ready=False failed_critical=['startup']   gated -> 503   agreement

Live, on a fresh process after the repair: `t+3..24 s` probe 503 `ready=false` `['startup']` while the
gated route is 503, `t+27 s` probe 200 `ready=true` and the gated route 401 — the two flip together.
(`db_pool` appears in `failed_critical` for a few seconds of some starts: a second honest critical
component warming up. One sample at `t+43 s` failed to connect during a synchronous antivirus process
scan and the next recovered — load, recorded rather than smoothed.)

**Checks actually run for this checkpoint**

- `tests/unit/test_readiness_agrees_with_the_startup_gate.py` → **7 controls**, including the
  disagreement assertion (it answers `200 ready:true` against the pre-repair code) and the
  no-rollback-during-startup separation.
- The readiness/health/auth-coverage family → **168 passed** (`test_readiness_follows_the_auth_store`,
  `test_readiness_probes_target_ready`, `test_health_async_dsn`, `test_health_result_cache`,
  `test_async_pool_listens_only_for_real_events`, `test_async_db_pool_accepts_every_dsn_spelling`,
  `test_database_url_is_authoritative`, `test_runtime_invariant_regressions`, `test_auth_coverage_ext`).
- The register/document family → **119 passed, 9 skipped** (the new file,
  `test_remaining_list_matches_the_register`, `test_review_surfaces_are_served_in_the_app`,
  `test_doc_metrics`, `test_frontend_data_reachability`).
- `correction_register.py --check` → 105 findings · OPEN 2 · PARTIAL 6 · OWNER 5 · FIXED 92 ·
  **document agrees**; `doc_metrics.py --check` → 0 drifted; `docs_registry.py --check` → 0 blocking;
  `docs_freshness.py --check` → 0 blocking; `gate_evidence.py --check` → 44/44 proven;
  `build_remaining.py --check` → RC=0.
- The register itself: F-34's row now carries **FIXED 2026-10-16** with the measured narrative, and
  `REMAINING.md` (regenerated by its script, never by hand) reads **94 rows · 87 fixed · 7 not
  closed** — the fix-list is one row shorter, and F-34 is off it.
- Not done here, and not claimed: the window is not made shorter. Startup is startup; this makes the
  window *honest*. The full pytest suite still has not completed in any session — the third attempt
  was stopped at 6 % with zero failures to stop it starving a two-core sandbox.

**Next action for the successor.** Next in the owner's queue is **F-50** (an unavailable Redis is
silently replaced by an in-process store — measured, fixed in the alerting reader only, unmeasured
elsewhere), then F-35 and F-37. The blueprint's remaining slices (channel gateway surface,
connected-data assistant) and the owner decisions outstanding (biometric scoping, `origin/main`'s two
unreconciled commits, spacing tier-value veto) are unchanged.

---

### 0.14 2026-10-16 checkpoint (fifth) — the skill ledger was still binding a strategy that changed six commits earlier

**Found by running the coverage gate**, not by looking for it. The gate maps a module to the test files
that exercise it; `core/startup_factories.py` (touched by F-34's docstring correction) maps to **50**
test files, one of which is the skill ledger's own suite — and that suite failed:

    FAILED tests/unit/test_component_skill_weighting.py::test_the_committed_ledger_agrees_with_the_rule_and_the_code
    DRIFT:
    MovingAverageCrossover: source changed since measurement — its weight is void until re-measured

**Pre-existence proven, not assumed:** the identical failure on a pristine worktree at the parent
commit (`git worktree add /tmp/wt-f34 d930106` → 1 failed, 36 passed).

**Cause.** `ml/component_skill.py` gives a component the weight its ledger records, and
`ml/component_skill_ledger.json` binds each weight to the **sha256 of that component's source** — an
edit to a strategy voids its weight until `scripts/measure_component_skill.py` runs again. Commit
`ee01415` ("MA crossover confidence dead-lock fixed") edited `strategies/ma_crossover.py`; the ledger
still named it at `d20e310a…` while the file was `4eeed2ec…`. Nothing noticed, because **no hook, no CI
step and no workflow names that script** — the gate that exists for exactly this had never run.

**Repair: re-measured, never hand-edited.** `python scripts/measure_component_skill.py` → 28
components, and the refresh is behaviour-neutral, which was checked component by component before it
was landed:

  - exactly **one** component differs, and only in its *record*: `MovingAverageCrossover`'s
    `view_rate` moved **0.0 → 0.0164** (the dead-lock fix is finally visible in the measurement) while
    its **weight stays 0.0000** and `passed` stays False (0.5757 < base rate 0.5792);
  - the only component with skill is still `SMCICTStrategy` at **0.0025**;
  - the diff is 40/40 lines: `measured_at` timestamps plus that one entry. No weight anywhere moved,
    so nothing about what the platform trusts changed — a stale record is current again.

**Wiring, so it cannot go unmeasured a second time.** New pre-commit hook `component-skill-ledger`
(`scripts/measure_component_skill.py --check`, about two seconds, `pass_filenames: false` because it
reads the whole ledger) scoped to the three things that can void a weight: the ledger itself, the two
rule modules (`ml/component_skill.py`, `ml/oos_skill.py`), and `strategies/**` / `ml/*.py`. Two tests
join the ledger's suite (**39 passed**): one asserts the hook exists, runs `--check`, reads the whole
file and covers those three triggers; the other **drives the refusal** — a ledger whose recorded
identity for `SMCICTStrategy` is replaced with a wrong digest makes the checker exit 1 naming that
component and the void. The failure is also cleared at source: `scripts/pre_commit_coverage.py
core/startup_factories.py` now exits **0** (62 % recorded debt) where it exited 1 before.

Adding a gate moved figures, and the repository's own mechanisms carried them instead of a hand edit:
`docs/GATE_EVIDENCE.toml` gained the row (falsification, wiring, and the stated limits, including that
the hook does not re-measure anything), so `gate_evidence.py` reads **45 gates · 45 proven · 0
unproven** (was 44/44), and `doc_metrics.py --refresh` rewrote the statements of that count in
`docs/ai/MASTER_OUTSTANDING.md` (12 figures, no prose).

**One bookkeeping note.** Staging that repair also committed the hook-authored `.secrets.baseline`
update, which is positional churn and nothing else: 1506 entries before and after, the same
`(filename, hashed_secret)` set, with line numbers and the recorded `--exclude-files` filter brought up
to date. No plaintext, no new finding, nothing removed.

**Next action for the successor** is unchanged: **F-50** in the owner's queue, then F-35 and F-37.

---

### 0.15 2026-10-16 checkpoint (sixth) — F-50's residue is a number now, and it is bigger than the row said

**The queue.** F-34 landed (`9daa1fd`, its checkpoint is §0.13) and the skill-ledger drift the coverage
gate exposed landed just before it (`62a0154`, §0.14). Both are pushed and the remote tip is verified.
This checkpoint is F-50, the second item in the owner's queue.

**What F-50 already had.** The root remedy: outside `development`/`dev`/`test` the in-process
`fakeredis` substitute is refused and `get_sync_redis()` answers `None`, logged CRITICAL, with
`redis_unavailable_reason()` recording `connect_failed`. Two layers, both tested
(`tests/unit/test_an_unreachable_redis_is_not_replaced_outside_development.py`, 9 tests, including one
that removes the environment check and shows the alert-history reader still refuses to take a count out
of a substitute). What the row still said, in its own words, was: *"Fixed in the alerting reader only
(WP-12); the rest is **unmeasured**, not clean."*

**It is measured now**, by `audit-2026-10/probe_redis_substitute_readers.py` — a syntax-tree census, not
a regex one — over every non-test module: **109 call sites of the two synchronous factories across 25
modules**, classified by *which path a caller takes when the store is absent*, with the return
expression it decided from stored per site in `audit-2026-10/f50-superadmin-store-census.json`.

    refuses        14   names the absence, or returns the documented None/False
    fabricates      6   answers [] where the caller hears "none exist"
    claims-success 21   answers ok: True where nothing was written
    delegates      56   verdict belongs to another function; reviewed, not judged here
    writes-only     9   the effect is the point; False is the documented answer
    unguarded       1   reviewed: artefact of a truthiness-AND guard (if rc and rc.get(...))
    unresolved      2   reviewed: nuclear_halt/resume, and they are exemplary — ok is already
                        local_halted and propagated, and failed propagation raises CRITICAL

**The 21 are not cosmetic.** `block_ip` answers `{"ok": true, "ip": ...}` with no store: the IP is not
blocked. `revoke_api_key` answers `{"ok": true}`: the key is still live. `max_risk_override`,
`activate_hedge`, `deactivate_hedge` report the risk posture changed. `set_user_flag_override` reports a
flag override in force that does not exist. Every one of them is a safety or security control telling
its operator that it acted.

**The 6 readers are not simply 503s.** Each has a second source (the DB audit log), so refusing the
whole read would take real data away from an operator. They need WP-12's shape: return what is readable
and say what is not (`availability: "unavailable"`, `unavailable_reason`, `measurement_status:
"unmeasured"`). Four of the six are called inside `except Exception` blocks — the swallow is the second
half of the defect, because it is what turns "the store was unreadable" into "there are none".

**The instrument's own falsification is recorded, because a screener that reports a clean tree is the
failure mode this whole audit is about.** Its first draft called 106 of 109 sites unguarded (it only
looked for the guard at the top level of the function); its second called 23 success branches fabricated
readings (it read `if rc:` backwards, so the *present* path was judged as the absent one). Each
correction narrowed exactly one class, and the file carries the reasoning next to the code. It exits
non-zero on `--check`, so it becomes the commit-time gate for this class **once the repairs land** — a
gate wired while it still fails would just be disabled.

**Next action, in order.**

1. Repair the 21 writers: refuse the claim (`{"ok": false, "error": "redis_unavailable", ...}`) where the
   effect did not happen; keep the returned data where the endpoint measured something real (the AV scan
   runs, the WAF rule is built) and say that the record was not stored.
2. Repair the 6 readers: availability in the payload, never `[]` as "none".
3. Then wire `--check` into `.pre-commit-config.yaml` with a `docs/GATE_EVIDENCE.toml` row — after the
   repairs, so the gate is green when it lands.
4. Then the queue continues: **F-35**, F-37, F-79, F-41/F-40, F-36.

Everything above was measured on this tree, at these commits, with these commands; nothing here is
inferred from an earlier run.

---

### 0.16 2026-10-16 checkpoint (seventh) — the 21 controls that lied about acting no longer do

**What landed.** `api/superadmin/_store.py` is now the one place a superadmin control decides what to do
when there is no store: `sync_store()` returns the client or `None`, `store_unavailable(control)` returns
the refusal in the shape those endpoints already used for failure (`{"ok": false, "error":
"redis_unavailable", "control": ..., "detail": ...}`). Nineteen sites were rewritten mechanically from
the census (asserted anchors, not string search) so each reads

    rc = sync_store()
    if rc is None:
        return store_unavailable("<control>")

before the `try:` that used to acquire the client: `block_ip`, `unblock_ip`, `revoke_api_key`,
`rotate_hsm_key`, `add_waf_rule`, `set_user_flag_override`, `max_risk_override`, `activate_hedge`,
`deactivate_hedge`, `clear_sanctions_hit`, `update_broker_routing`, `trigger_regulatory_report`,
`update_retention_policies`, `broadcast_message`, `reset_rate_limit_counter`,
`record_reliability_snapshot`, `generate_report`, `run_stress_test`, and `delete_report`'s cached-CSV
deletion.

Two took judgement instead of the pattern, and both are recorded in the FINDINGS section:

  - `trigger_antivirus_scan` keeps `ok: True` — the scan is ClamAV's result, not a store's — and now says
    `result["stored"] = False` with `store_error: redis_unavailable` and a sentence stating the status was
    NOT recorded. Withholding a real scan result would be the same defect pointing the other way.
  - `_probe_websocket_server` was reviewed and cleared: its subject is the WebSocket server, Redis only
    carries the client count, and its fallback already says "no client count available". The census now
    records it as **`reviewed-honest` with its reason attached**, because a screener's reading is not
    evidence when the code disagrees.

**The instrument was blind to its own repair, and that is fixed.** After the rewrite the census reported
89 call sites instead of 109 and zero `claims-success` — twenty acquisitions had become `sync_store()`
calls it did not look for, so it could not see what it had just fixed. `FACTORY` now includes
`sync_store`, the sanctioned accessor; the re-run reads **109 call sites · 33 refuses · 0
claims-success · 6 fabricates · 1 reviewed-honest · 3 unresolved**, and the 6 are the readers.

**Evidence.** `tests/unit/test_a_superadmin_control_without_a_store_does_not_claim_success.py` — **58
passed** — drives every repaired control twice: with no store, where each must refuse, name itself, and
carry no truthy value under the key it used to claim; and with a `fakeredis` store present, where each
must behave as before, because a repair that breaks the working path is not a repair. The end-to-end case
drives `block_ip` with a store (the block is read back out of Redis) and then without one (the refusal
carries no IP). Also run: the nuclear/feature-flag/compliance families (266 passed), the admin field
contracts and router registries (158 passed, 1 pre-existing failure proved pre-existing on a pristine
worktree at `54a0e92`: `test_audit_fixes.py::TestImpersonateToken::test_impersonate_token_accepted_by_decode_access_token`).

**Live on this machine, not only in tests.** A fresh instance (`uvicorn app:app`, port 8000, the
repaired tree) answered `/api/health/ready` with **503 `ready=false failed_critical=['startup']`** at
t+4…12 s and **200 `ready=true failed=[]`** at t+16 s — the F-34 startup component flipping with the gate
it names. Signed in as the bootstrap superadmin, `POST /api/superadmin/platform/broadcast` answered
**200 `{"ok": true}`** with the store present, which is the working path the repair must not break.

A second instance was then started with a store that is not there —
`APP_ENV=staging REDIS_URL=redis://127.0.0.1:6399/0`, nothing listening — and it booted. Its log carries
**30 `refusing the in-process substitute`** CRITICAL lines, and `/api/health/ready` answered **503
`ready=false failed_critical=['token_revocation']`** with the component list naming it:
`redis -> down (Error 111 connecting to 127.0.0.1:6399)`, `token_revocation -> down (token revocation
store unreachable — authenticated requests are refused while revocation status cannot be verified)`,
`startup -> healthy (startup complete — the startup gate is open)`. Every authenticated request —
broadcast, `block-ip`, the antivirus scan — answered **503** with *"Authentication service temporarily
unavailable: the token-revocation store cannot be reached…"*: the platform refuses at the auth layer
before the repaired endpoints are reached, so on that path nothing can report a success it did not have.
That auth-layer refusal is pre-existing (F-33/F-50's revocation doctrine), not part of this repair; the
repaired refusals themselves are proven by driving each endpoint with the factory patched to `None`.
Both probe servers were stopped afterwards; the development instance still runs the repaired code.

**One consequence of stopping the probe, recorded rather than tidied away.** SIGTERM to the staging
instance ran its shutdown handler, which **latched the kill switch** — `kill_switch.flag`, gitignored, is
shared state, so the development instance on port 8000 now reports it too: `/api/health/ready` answers
**503 with `failed_critical: ['kill_switch']`** and the component detail `ACTIVE: [file]
risk_manager:OS_signal:SIGTERM`. That is the platform working: a process that dies by signal leaves a
latch on purpose, and the next process reads it.

It was **not cleared**, and the reason is worth recording: the sanctioned path,
`POST /api/superadmin/nuclear/resume`, answered **403 — "Superadmin nuclear operations require 2FA
verification. Log in again with a valid TOTP code."** Clearing a safety latch is an operator action
behind a second factor, not something an agent does to make a readiness probe green, and deleting
`kill_switch.flag` by hand would be the same bypass in a smaller font. So the live development instance on
:8000 stays in that state until an operator with 2FA resumes it (the test harness's own
`KillSwitch.reset_for_testing()` is the in-process equivalent for tests). The staging probe on :8011 was
stopped; nothing else is listening.



**Remaining, and it is one shape in seven places.** Six readers answer `[]` where the caller hears "none
exist" — `_load_aml_alerts`, `_load_sanctions`, `_load_remediation_log_from_redis`, `_load_gdpr_requests`,
`_load_reports`, `_load_tenants` — and `reporting.delete_report` turns the same `[]` into a **404 "Report
not found"**, which is F-50's original shape exactly. They must NOT become 503s: each has a second source
(the DB audit log), so the repair is WP-12's — return what is readable and carry
`availability: "unavailable"` / `unavailable_reason` / `measurement_status: "unmeasured"`. Four of the six
sit inside `except Exception` blocks, and the swallow is the second half of the defect.

**Then**: wire `probe_redis_substitute_readers.py --check` into `.pre-commit-config.yaml` with a
`docs/GATE_EVIDENCE.toml` row, once only the 6 readers and their callers remain — a gate wired while it
still fails would just be disabled. Then the owner's queue continues: **F-35**, F-37, F-79, F-41/F-40,
F-36.

---

### 0.17 2026-10-16 checkpoint (eighth) — the readers stopped answering "none", and the gate that says so can refuse

**F-50 is closed, both halves.** §0.16 landed the 21 controls that reported `ok: true` with nothing
written. This one lands the other direction, which the census had left named-but-open: six loaders and
five savers in `api/superadmin/` acquired the client *themselves*, so `[]` meant both *the store answered
and holds none* and *the store never answered* — and `delete_report` plus the three whitelabel GETs turned
the second fact into **404 "not found"**, the report download into **404 "Report not found"** and the
remediation log into `total: 0`, *no remediation has ever been taken*, on a page whose purpose is incident
review.

`api/superadmin/_store.py` gained `read_json_list`, `read_text_value` (the generated CSVs are text, not
JSON) and `write_json_list`; they answer **the reading and the reason**, and the reason vocabulary is
WP-12's (`redis_unreachable` / `redis_not_configured` / `redis_substitute_not_connected` /
`{what}_store_unreadable` / `{what}_store_not_a_list`, surfaced as `availability`, `measurement_status`,
`unavailable_reason`, `total_unfiltered: None`). Three shapes were chosen per route and each is the
repair, not a detail:

* **a read whose whole answer is a measurement is 503 with the reason** (`store_unreadable`) —
  `get_tenant`, `get_tenant_api_keys`, `get_tenant_usage`, the report download — and the 404 is still
  issued when the store *did* answer and the record is not in it (both directions asserted);
* **a read that merges the store with the audit log or the in-process healer keeps its rows and says which
  half is missing** (`store_read_note`) — the AML queue, the sanctions queue, the GDPR request list,
  `get_remediation_log`;
* **a read-modify-write refuses.** This is the destructive half, and it is why the repair is not cosmetic:
  every one of these routes writes back the whole list it read, so a failed read plus a successful write
  replaces the store's contents with the single row the route built — and the "not found" branches
  *appended*. Eleven controls now refuse before touching the list, and the three corruption tests assert
  the store's raw value is **byte-identical** afterwards, because "it refused" is not the property that
  matters; "it did not overwrite" is.

The substitute is refused on reads and accepted on writes, deliberately: in development it *is* the store
(every local run writes to it), but an absence read out of it is an absence by construction, not a
measurement of the real one (WP-12's rule, §0.16's precedent).

**The census, re-measured: 98 call sites across 24 modules — 58 delegate, 30 refuse, 5 write-only, 0
unresolved, 5 reviewed-honest, and zero that fabricate, claim success or sit unguarded.** Two gaps had to
be closed for that number to mean anything, and both are the same lesson the writer half taught one pass
earlier:

1. **The census went blind where it had just acted.** The eleven rewired sites no longer acquire the
   client, so they left the population — the *decision* is visible (`_store.py`'s three helpers are
   counted and judged) but a caller that drops the reason is not. Covered by
   `tests/unit/test_every_reader_of_the_superadmin_store_handles_the_reason.py`: it audits every call of
   those helpers, directly and through the `_load_*`/`_save_*` wrappers, and fails when a caller keeps the
   reading without the reason; the eleven wrappers are pinned by name so the check cannot go quiet by
   losing one. Its own first draft passed both mutations (it filtered sites by the *called name* instead
   of the wrapper's kind), which is why it is mutation-tested rather than trusted.
2. **The gate that enforces gates could not see the new hook.** `scripts/gate_evidence.py` discovered
   pre-commit hooks only through `scripts/…` entries, so a probe under `audit-2026-10/` was exempt from
   Rule 1 by the shape of its path — the same hole the `python -m` entries had. The grammar now includes
   `audit-2026-10/probe_*.py`; the gate is discovered, and the ledger reads **46 gates · 46 proven · 0
   unproven** (`doc_metrics` refreshed 45 → 46 in `MASTER_OUTSTANDING.md`).

**New gate:** `f50-reader-census` in `.pre-commit-config.yaml` runs
`audit-2026-10/probe_redis_substitute_readers.py --check` over any change under `api/`, the store factory
or the probe itself. Nine injected defects are caught across the three new/extended test files (six on the
routes — the reason dropped, the 503 guard removed, the write guard removed, the reading kept — two on the
audit file, one on the wrapper pin), and the census itself is driven on a throwaway tree in both
directions: `return []` on the absent path exits 1, `availability: 'unavailable'` exits 0.

**The four rows the screener could not resolve were read, and the reading is recorded where the gate
reports it.** `unresolved` used to be a dead end — `REVIEWED_HONEST` only cleared sites already classified
`fabricates`, `claims-success` or `unguarded`, so a row a person had read stayed in the tally for ever and
a *new* unresolved row would have been indistinguishable from the four old ones. A reviewed site now
clears whatever class it was given, and the notes say why each is honest: `nuclear_halt` and
`nuclear_resume` must **not** refuse when the store is down (they name the absence in
`legs['propagation'] = 'no_client'`, warn that other pods are still trading, and return
`ok = local_halted and propagated`, which is `False` — the local halt still happens, and a refusal here
would make the emergency control unreachable exactly when it is needed); `trigger_antivirus_scan` ran the
scan it reports and says inside the result that the status was not stored; `get_dependency_graph` names
the ML node `unknown` and describes the unread key. **0 unresolved** is now the baseline, and the next one
the screener cannot resolve is a queue entry rather than a permanent row.

**One more site stopped fabricating:** `system_health.py::get_dependency_graph` reported the `ml` node as
`degraded` whenever the store was absent *or was the substitute* — a claim about the ML node out of a
store that never answered. It answers `unknown` with the reason now, and `degraded` only when the store
answered and holds no `ml:model:status`.

**Found while running the batteries (pre-existing, not caused by this pass).**
`test_superadmin_capabilities_are_server_enforced.py` reported `trading_interventions.py`'s five endpoints
as carrying no server-side role dependency. They are the most strictly guarded in the package (each
depends on `_require_intervention_authority` → `require_superadmin_2fa`), and the failure is pre-existing
at `4048056` — proven in a detached worktree, not assumed. The scan now resolves wrappers transitively
through `Depends(...)` and only through it, excluding route handlers so the map cannot inflate; the
indirection is pinned in both directions (the test fails when the wrapper loses its guard, and when a route
loses its dependency outright). Two tests were also given the store they claim to be testing: the broadcast
refusal test patches the factory to `None`, and the WP-12 reason test owns `REDIS_URL` — with the variable
exported in the shell, both were testing the environment.

**Checks actually run for this checkpoint** (all on this tree, `REDIS_URL` exported as §0.8 says):

| Check | Result |
| --- | --- |
| `tests/unit/test_a_superadmin_control_without_a_store_does_not_claim_success.py` | **58 passed** (§0.16's file; unchanged assertions, the store fixture now supplies a client judged *connected*) |
| `tests/unit/test_a_superadmin_store_read_that_failed_is_not_an_empty_answer.py` | **58 passed** — new; 11 controls refuse, 4 measurement-reads are 503 (and 404 when the store answered), the corrupt-key writes leave the value byte-identical |
| `tests/unit/test_every_reader_of_the_superadmin_store_handles_the_reason.py` | **6 passed** — new; wrapper resolution, the 11 pinned wrappers, the census wiring, the census refusal driven on a throwaway tree |
| 8-file superadmin battery (`test_superadmin`, both F-50 files, WP-12's two files, diagnostics, whitelabel) | **388 passed** |
| 8-file surface battery (`api_exception_leak`, `audit_trail_returns_its_fields`, `admin_ui_field_contracts`, `missing_endpoints_are_diagnosable`, `audit_payload_decoding`, 3 `test_superadmin_*`) | **121 passed** (was 120 + the pre-existing role-gate false positive, now repaired) |
| Mutation runs | **14 injected defects, 14 caught** (3 route/reason + 3 role-gate + 6 audit-file + 2 census, listed above) |
| `audit-2026-10/probe_redis_substitute_readers.py --check` | **RC=0** — 98 sites; 0 fabricate, 0 claims-success, 0 unguarded, **0 unresolved** (the four were read and recorded in `REVIEWED_HONEST`), 5 reviewed-honest |
| `tests/unit/test_diagnostics.py` (2 new) + `test_missing_endpoints_are_diagnosable.py` | **79 passed with and without `REDIS_URL`** (was `2 failed, 77 passed` without it); the new pair catches the pre-fix engine (driven, 1F) |
| `scripts/pre_commit_coverage.py security/diagnostics.py` · `api/superadmin/diagnostics.py` | **DEBT 73%** · **DEBT 29%** — both recorded under ADR 0017 (67.63% and 21.90% measured at `4048056`); `api/superadmin/diagnostics.py` had been blocking the pass all along under the 2-test symptom |
| `tests/unit/test_superadmin.py` · F-50 + ratchet + gate-evidence battery | **152 passed** · **209 passed, 3 skipped** |
| `pre-commit run --files` over the pass | the coverage hook is what found F-188; see the block below for what it reported per module |
| `scripts/gate_evidence.py --check` | **46 gates · 46 proven · 0 unproven** |
| `scripts/doc_metrics.py --check` | 13 living documents · 40 figures · **0 drifted** (refreshed 45 → 46) |
| `scripts/docs_registry.py --check` · `docs_freshness.py --check` | 0 blocking, 1 baselined · 0 blocking, 0 baselined |
| `scripts/correction_register.py --check` | 105 findings · OPEN 2 · PARTIAL 6 · OWNER 5 · **FIXED 92** |
| `audit-2026-10/build_remaining.py --check` | REMAINING.md matches its sources |
| `scripts/frontend_drilldown_ratchet.py --check` · `scripts/measure_component_skill.py --check` | 0 display-only, 0 thin · 28 components agree |

**Found by the coverage gate while committing — F-188, pre-existing and repaired here.** The
`pre-commit run --files api/superadmin/*.py` coverage hook ran
`tests/unit/test_missing_endpoints_are_diagnosable.py` and two tests failed, both on `StopIteration`
looking for a `data_feeds_module` finding: `security/diagnostics.py::_check_data_feeds` delivered F-33's
honest gap ("REDIS_URL is not configured — feed freshness cannot be checked") as a
`return [ DiagnosticResult(...) ]` from the middle of a builder, so the probe below it never ran and a host
with no `REDIS_URL` produced a diagnostic that never mentioned the data feed at all — fewer findings
reading as fewer problems, the same defect class as an empty answer for a store nobody could read. Both
failures reproduce on a clean worktree at `4048056` (`/tmp/wt-diag`), where the file also measures
**67.63%**; the two tests passed only when the variable happened to be exported in the shell, the third
ambient-environment trap in this pass. The Redis key scan moved into
`_check_redis_feed_keys(results, url, t0)` — a pure move — and the gap is appended, so the module probe
runs in every environment. Two regression tests in `tests/unit/test_diagnostics.py`
(`TestAnUnconfiguredRedisUrlDoesNotHideTheCheckBelow`) assert both findings coexist with the variable
removed and that a configured-but-refusing URL still reports the scan's failure; driven against the
pre-fix engine (restored from `/tmp/diag-before-fix.py`) the first fails and the second passes.
`79 passed` for `test_diagnostics*.py` + the missing-endpoint file **with and without** `REDIS_URL`
(against `2 failed, 77 passed` before). Touching the file put it in front of the coverage hook twice: it
is below the floor and was unrecorded, so it is **recorded as DEBT** in
`docs/COVERAGE_UNMEASURABLE.txt` under ADR 0017 with the four conditions evidenced (67.63% at HEAD on a
clean worktree, 73% after, both written down, ADR cited) — the hook reports it rather than blocking, and
the entry tells whoever raises it to delete the line. `api/superadmin/diagnostics.py` needed the
same entry for the same reason: it is below the floor and unrecorded, and it had been blocking this
pass from the start under a different symptom (its own pairing failed on the two F-188 tests), so
the debt was there to record either way — 21.90% at HEAD, 29% now.

**Live confirmation, after the commit (a staging instance on `:8011` serving `874d0ad`).** The reader
repair was confirmed against a running server, not only in tests. `POST /api/auth/login` 200, then two keys
on the live development store were corrupted on purpose and the same routes were called before and after:

| Call | Store reachable, key absent | Key corrupted — the F-50 case |
| --- | --- | --- |
| `GET /api/superadmin/whitelabel/tenants` | 200 · `availability: "measured"`, `total_unfiltered: 0` | 200 · `availability: "unavailable"`, `unavailable_reason: "tenants_store_unreadable"`, `total_unfiltered: null` |
| `GET /api/superadmin/whitelabel/tenants/does-not-exist` | **404** `Tenant not found` — a measured absence | **503** `{error: redis_unavailable, reason: tenants_store_unreadable, note: "get_tenant: the store could not be read — this is not a claim that the record is absent"}` |
| `GET /api/superadmin/compliance/sanctions` (a merged read) | 200 `{hits: [], total: 0}` | 200 `{hits: [], total: 0, store_availability: "unavailable", store_unavailable_reason: "sanctions_store_unreadable"}` |

The two keys were then deleted, which restored the store exactly (only the pre-existing
`superadmin:system_health:backups` key remains), and the first call reads `measured` again. That contrast is
the whole pass: the 404 is still a 404 when the store answered, and it is a 503 naming the reason when it
did not. The staging instance was stopped after the check; the dev instance on `:8000` still reports the
kill-switch latch left by the previous session's shutdown (2FA resume, deliberately untouched).

**Not run, stated:** the full pytest suite (it does not fit in a session; targeted batteries only, as
§0.7 says), the live browser sweep (nothing in this pass changes a rendered surface except the
`get_dependency_graph` node status), and the coverage gate per changed module beyond what the commit path
ran — which was the whole of `api/superadmin/*.py` plus `security/diagnostics.py`: `_store.py` 87% and
`platform.py` 89% **OK**, and the rest already recorded DEBT (compliance 48, risk_management 30,
reliability 52, whitelabel 50, gdpr 36, broker_management 22, security 32 — none of them touched by this
pass).

**Next action for the successor:** this pass is committed as **one** commit carrying both halves — the
F-50 reader half (with the census gate, the role-gate repair and the readers' tests) and the F-188 check-9
repair (with its two regression tests and the ADR 0017 debt entry). It is one commit and not two because
the figures they move interlock in the same files (`docs/ai/MASTER_OUTSTANDING.md` carries both the
`gates_total` 45 → 46 the census row adds and the `coverage_debt` 214 → 215 the debt entry adds), and a
commit that leaves a doc gate red is worse than a larger one that does not. The coverage gate is satisfied
for every changed module (`_store.py` 87% and `platform.py` 89% OK, the rest already recorded debt,
`security/diagnostics.py` newly recorded at 73%, `api/superadmin/diagnostics.py` at 29%). If the tip does not carry it, none of the above is
landed. Then work the queue: **F-35 → F-37 → F-79 → F-41/F-40 → F-36**, each with reproduce → regression
test → repair → verify.


### Where the work stands (end of the 2026-10-12 session)

| Area | State |
|---|---|
| Colour — computed pass | done, 96 routes, `colour/contrast-rendered.json` (2 762 elements below floor) |
| Colour — pixel pass | done, `colour/ground-sampling.json` (1 016 confirmed, 403 cleared, 330 indistinguishable, 1 013 out-of-range) — folded into F-43 |
| Colour — landing caveat | `/` and `/landing` carry `caveat` (MC-11, un-scrolled `useInView` sections); never quote their rows bare |
| Click sweep (operating pages) | **running / resumable** — 69 priority routes, ≤10 controls each, superadmin, destructive labels never clicked |
| Session stability | F-46 written from a reproduced curl transcript + source; the sweep counts `session_recoveries` |
| Depth/spec | `spec/INSTITUTIONAL-PAGE-SPEC.md` + `depth/SUMMARY.md` committed |
| Not yet run | dark-theme contrast pass (`FORCE_THEME=dark`), scrolled landing re-test (9 wrappers), `build-page-spec.py` re-run against the new `links/links.json` |**

---

### 0.26 2026-10-16 checkpoint (seventeenth) — the sandbox recycled, the work was recovered losslessly, and the recovered stack found two more user-visible defects

#### 1. The recycle and the recovery (no work lost)

The sandbox recycled mid-turn. On return the repository was at the session-start commit `a1e4036` with the
git refs and index reset, gitignored state gone, and no processes running — but **the worktree files were
the pushed tip**. Verified rather than assumed: all 143 untracked files were byte-identical to
`origin/arena/340fc2bc-hopefx-ai-trading` (`git hash-object` per file) and `git diff --numstat` against
that ref showed **0 insertions on disk** — nothing existed locally that the remote lacked. Recovery was
therefore `git reset --mixed 3d6bbab37`, which rewrote no file: HEAD is the pushed tip, the tree is clean,
and `git status -sb` shows no divergence.

Rebuilt from the documented recipe (§5 + §5b), all of it re-measured rather than assumed:

| Step | Result |
|---|---|
| `.venv` + `requirements-ci.txt` (minus hdwallet) + dev set | core imports OK; `pre-commit` and `detect-secrets` installed for hook work |
| `scripts/bootstrap_dev.py` | `.env` (203 keys), users seeded, SQLite schema at alembic head `b0c9d8e7f6a5`, `static/` detected |
| `redis-server` | **redislite was not installed** — installed it, then started Redis 6.2.14 on :6379 **with the password `.env` carries** (`REDIS_PASSWORD` is generated by bootstrap; a password-less server produced `AUTH <password> called without any password configured`, which degraded *every* Redis-backed component to in-process fallback) |
| API | `uvicorn app:app` on :8000, `/api/health` → `ready: true`, and with the password set: `EventBus connected to Redis`, `PaperTradingBroker: Redis state persistence connected`, `DataLayerRedisStore: auto-connected`, `OHLCVStore: Redis connected` |
| Frontend | `npm ci && npm run build` → `static/` (this runs `tsc --noEmit` first, so the type-check rode along) |
| Browser | `audit-2026-10/browser` has **no lockfile**, so `npm ci` fails there by design — `npm install` (82 packages). The chromium archive is `al2023.tar.br` in the installed version, not `al2023.br`; the new probe accepts either name |

#### 2. The instrument repair, proven end to end through the interface (§6)

`audit-2026-10/browser/allowlist-ui-proof.mjs` signs in through the app's own form, opens `/ai-chart`,
drives the **app's own** `<select title="Select instrument">`, and records the requests the page makes.
Result on the recovered stack:

* sign-in → `/master-control`; the picker offers **17** instruments;
* **all nine** previously-refused instruments are offered (`XAG/USD, NZD/USD, USD/CAD, US30, US500,
  NAS100, USOIL, UKOIL, XPT/USD`) — 9/9;
* selecting `XAG/USD` issues `GET /api/trading/ohlcv/XAG%2FUSD?timeframe=1h&limit=13000` → **503**, and
  the `XAU/USD` control issues the same shape of request → 503. Before the repair this request was the
  400 refusal, which is exactly what the picker's second half used to produce;
* the route was also probed in every form the UI can emit — `XAGUSD`, `XAG/USD` (unencoded, `{symbol:path}`),
  `XAG%2FUSD`, `XAG_USD`, `xagusd` — **all 503**, and unauthenticated is still **401**.

**Not proven, and not claimed:** that candles exist. No provider is configured, so 503 is every
instrument's honest answer. Evidence: `live-evidence/allowlist-live-2026-10-16.txt` (regenerated after the
recycle, now including the pair/encoded/underscore forms) and `live-evidence/allowlist-ui-proof-2026-10-16.json`.

#### 3. Two more user-visible defects — found by running the proof, fixed, re-proven

The browser proof is what surfaced these; neither was in any list.

* **F-215 (row 120) — the chart blamed the reader for a deployment setting.** The empty state said "…
  fetching from the live price layer. If this persists, check your internet connection" while the service
  had just answered `503 ohlcv_unavailable` because no feed is configured. Now classified:
  `frontend/src/features/chart-bot/utils/noDataReason.ts` separates *no source configured* (503) from
  *session refused* (401/403), *service failed* (5xx), *request never completed* — the only case that
  mentions connectivity — and *nothing recorded yet*. The live page now reads: "No market-data source is
  configured for XAG/USD 1h on this deployment. The market-data service said: 'No real OHLCV data available
  for XAGUSD 1h… Configure a live data feed (GOLDAPI_IO_KEY, OANDA_API_KEY, etc.).' This is a deployment
  setting, not a problem with your connection."
  **The repair had a defect of its own, caught the same way**: the first version read the body's top level
  and printed `"[object Object]"` on the live page, because the fixture had been typed from the same
  misunderstanding as the parser. The real body nests everything under `detail` — captured, unwrapped, and
  the test rewritten from the captured response rather than from the type.
* **F-216 (row 121) — the AI identity banner was crushed by its own badge.** On `/ai-chart` the surface's
  purpose line rendered one word per line in a ~30px column, because the route badge's long "no model can
  answer" notice had `flexShrink: 0` and no bound. The banner now wraps and the identity block has a basis
  (`flex: '1 1 240px'`); the badge bounds its notice (`maxWidth: min(64ch, 100%)`). Re-proven live: the
  banner reads normally with the notice wrapped beneath it.

Tests added (all green): `the_chart_says_why_it_has_no_data.test.ts` (**5 passed**, including the control
that genuine connectivity failure still says so) and `the_ai_identity_banner_cannot_be_squeezed.test.tsx`
(**1 passed**, asserting the mechanism because jsdom computes no layout). `tsc --noEmit` clean, `eslint`
clean on all six touched files, `npm run build` clean.

#### 4. What is still not run (do not read these as done)

* The **full `tests/unit` sweep** was restarted on the recovered tree; the earlier attempt died with the
  sandbox and its log no longer exists. No figure from it may be quoted.
* The `allowed_actions=` grep hits in `test_agent_actions_are_enforced_not_prompted.py`,
  `test_agent_network_agents_delegate_and_never_invent.py` and `test_ai_tool_bus.py:52` are still
  unverified as legitimate `register(...)` kwargs.
* §6's delegation half — an agent requesting a capability through the ToolBus with observable progress —
  is not part of this checkpoint's proof.

## 1. What happened

The sandbox was reset at ~15:30 on 2026-10-12 (uptime went to 0 min: no server, no Redis, no
`/tmp` harnesses, no tokens). The **entire audit workspace `/home/user/hopefx-audit/` was not
restored** — it no longer exists anywhere on the filesystem (searched `/`). Lost with it:

| Artifact | Size / content | Status |
|---|---|---|
| `INSTITUTIONAL-PAGE-SPEC.md` | 1 486 lines / 181 602 chars · 100 per-page blocks · 27 web citations | **LOST** |
| `FINDINGS.md` (F-01…F-30), `UI-PAGE-AUDIT.md` | prioritized register | **LOST** |
| `ui/drilldown/drilldown3.json` | corrected drill-down, 17 pages / 48 clicks | **LOST** |
| `ui/anatomy/superadmin.json` + per-route screenshots | 98 routes, navMode + settled | **LOST** |
| `ui/page-facts/` (97 files), `page-scorecard.tsv`, `capability-matrix.tsv`, `hidden-groups.tsv`, `page-add-backlog.tsv`, `page-source-features.tsv`, `color-audit.json`, `digest-links.txt`, `route-sources.json`, `page-inventory.tsv` | measurement stores | **LOST** |
| `build-spec-*.py`, `build-backlog.py`, `feature-scan.py`, `browser/*.mjs` | generators and probes | **LOST** |
| `run/audit.db` | runtime DB (orders 0 / positions 0 / trades 2) | **LOST** (re-created by bootstrap) |

**Lesson encoded here:** audit artifacts written **outside the git working tree are not durable**.
From now on every deliverable is written **inside this repository's working tree**, and — by explicit
user instruction of 2026-10-12 ("Commit and push your adults so it can be save and continue what Ure
doing") — committed and pushed to the session branch so a sandbox reset cannot destroy it again. That
instruction is scoped to audit output under `audit-2026-10/`; production-code changes still require
separate authorization. Commits so far: `445f5a8` → `7fbb709` → `e743063` → `7eee903` → `8f39c4d` →
`d82b93e` → `7982152` → `0fe54ec` → `2cd5a11` → `0129a0d` → `ddadd9c` → `87fa1b6` → `034c6db`.

**What survived:** the git checkout only — repo clean at `801245b`, branch `arena/ba94b376-hopefx-ai-trading`
(no commits on it yet), `main` = `801245b`.

---

## 2. Verified intact / independently re-derived this turn (after the reset)

| Claim | How re-verified | Result |
|---|---|---|
| Repo at audited commit, clean tree | `git status --porcelain`, `git log -1` | 0 changes, `801245b` |
| Route denominator (98) | `grep -c '<Route ' frontend/src/App.tsx` | **96 static routes** + dynamic (`/positions/:id` etc.) ⇒ 98 measured routes |
| Sidebar reachability denominator | `grep -cE "path: *['\"]" components/sidebar/navConfig.ts` | **68** entries for 98 routes ⇒ 25–30 unreachable, unchanged |
| Backend boot contract | `config/startup_validator.py` | app starts with **SQLite + no Redis** out of the box (fewer deps than the 2026-10-12 morning session, which ran a scratch Redis 6380) |
| Canonical frontend artifact | `app.py:258` | `CANONICAL_FRONTEND_ARTIFACT = "static"` — backend serves the built SPA from `static/` (corrected in WP-09; it read `frontend/dist` until then, a path no build creates — F-32) |
| Alert history store contract | `curl` on two live instances — one with Redis 6.2.14, one with `REDIS_URL` at a closed port | Real Redis: `measured`, `/alerting/fired/{id}` **200** with its rule. Dead Redis: **503** `redis_substitute_not_connected` (WP-12 — until then it answered `measured`/`0`/**404**, out of a fakeredis substitute — **F-50**) |
| Headless browser | `@sparticuz/chromium` + `puppeteer-core`, `LD_LIBRARY_PATH=/tmp/al2023/lib` | **HeadlessChrome/153.0.8010.0** launches in 317 ms — *same major version as the lost evidence*, so re-measurement is comparable |

---

## 3. Findings register — content lost, titles recoverable from session record

`F-01`…`F-30` were unique and non-duplicated at delivery. The register text is lost; the
following cross-cutting results were reported and are **pending re-verification against
measurement** before being re-asserted:

- **F-29 — no page drills down.** Corrected run: 17 pages / 48 real clicks = **33 no visible result
  (69 %)**, 8 change in place, 7 leave the page, **0 open a record's detail view**. Superseded
  22-page/64-click run (43/13/7/1) was invalidated by a digit-stripping detector.
- **F-30 — same route, two pages by arrival mode** (fresh hard load vs in-app): unknown path on hard
  load bounces to `/login` despite a valid session; in-app it shows the app's own "Page not found".
- Depth grades (98 routes): **D5×0, D4×2, D3×19, D2×53, D1×23, D0×1** ⇒ 77 of 98 are D0–D2.
- Capability vocabulary: on **no** measured page — `market, oco, algoorder, reduceonly,
  concentration, limits, benchmark, hyperopt, runbook`.
- Sidebar: 68 entries for 98 routes ⇒ **25 unreachable**, incl. consequential `/backtest`,
  `/trading`, `/ai-charts`.
- `/replay` — 5 of 8 controls leave the page (the user's original complaint, confirmed).
- Only 4 files declare tab arrays; **no column configuration anywhere**.
- 436 of 1 100 endpoints (66 groups) have no front-end caller.
- Light theme: 291/742 contrast failures; worst page `/trade` (92/148).
- Thinnest pages by rendered chars: `/strategy-builder` 435, `/teams` 482, `/news` 494,
  `/2fa-setup` 496, `/support-console` 499.
- Duplicate routes: `/pricing`≡`/upgrade`, `/audit`≡`/audit-log`, `/status`≠`/system-status`,
  three chart routes, three social routes.

---

## 3b. Instruments rebuilt in the repository (this is what to re-run)

Every instrument is committed next to its output, so a later session re-runs rather than re-derives.

| Instrument | Output | Purpose / status |
|---|---|---|
| `browser/anatomy.mjs` | `anatomy/superadmin.json` + `anatomy/shots/*.jpg` | Per-route DOM capture, **content-scoped** (`counts_content`, labels, headings inside `<main>`); records markers, API calls, failures; resumable, reuses existing screenshots. Running as of 2026-10-12 16:2x. |
| `analyze-anatomy.py` | `depth/per-page.tsv`, `depth/SUMMARY.md` | 4-floor institutional rubric per route (live surface, sections, operability, states). **F4 drill-down is deliberately unscored here.** |
| `browser/links.mjs` | `links/links.json` | Content-scoped link/control inventory incl. href classification (`detail-child` vs `top-level-nav`) — answers F4. |
| `browser/drilldown.mjs` | `drilldown/drilldown.json` | Operating-page test: does a click produce its result **on this page**? Snapshots now content-scoped; per-click API attribution; destructive labels never clicked. |
| `source-features.py` | `source/page-features.tsv` | 36 institutional features per component, with line numbers — the "design vs rendered" half of MC-8. |
| `contrast-audit.py` | stdout (exit 1 on failure) | Reproduces F-38 pair-for-pair (dark 9 / light 19 / AI 7); refuses to report from a partially parsed stylesheet. |
| `build-page-spec.py` | `spec/page-specs.json`, `spec/INSTITUTIONAL-PAGE-SPEC.md` | Per-page verdict + class-appropriate additions tagged by baseline row. |
| `INSTITUTIONAL-BASELINE.md`, `RESEARCH-notebook.md` | — | The yardstick (B1–B6) and the cited sources behind it. |
| `browser/domcheck.mjs` | stdout | One-off DOM probe that settled the content-root question (kept because it is how the claim was verified). |

**Two instrument traps are recorded in `FINDINGS.md` F-38 and MC-5/MC-8** — a parser that silently
reported one palette for all three themes, and whole-document counts that measured the sidebar. Both
produced *plausible smaller* answers, which is why the current scripts carry refusal guards.

---

## 4. Open items carried over (none of these were completed)

1. **Late-fill re-measure (idle).** Fresh-vs-in-app char gaps (`/ai-core` 370 vs 6 876, `/home`,
   `/journal`, `/orders`) were **hydration late-fill**, and 45–47 s fresh-load stalls were
   **contention artifacts** of a ~90 % CPU probe running concurrently — must be re-measured with an
   idle machine before anything is published as a defect. Durable item: unknown-route→`/login` bounce.
2. **Drill-down coverage gap:** `/terminal`, `/copy-trading`, `/nuclear`, `/settings`, `/calendar`
   were never re-probed with the corrected detector.
3. **Unit-suite denominator:** full run exited `124` (timeout) at 42 % → pass/fail denominator for the
   whole suite is still unknown. `run/unit-full2.log` is lost.
4. **`/mobile` two-behaviour wording** (F-24): two different behaviours observed on the same
   breakpoint, wording not finalized.
5. **`crash-probe.mjs` block attribution bug** — probe-side, not app-side: attribution of which block
   crashed was unreliable; do not cite its per-block output.
6. **Trader DB counts** (0 orders / 0 positions) must be re-checked before any trader-side re-sweep,
   else "empty state" and "broken data path" are indistinguishable.
7. **Kill-switch re-arm at 10:42:59** on 2026-10-12 — re-check whether the kill switch is armed/
   deactivated in the rebuilt environment before running anything that touches trading paths.
   (Boot log of the rebuilt backend reports kill switch 0 / deactivated; re-check before trading paths.)
8. **`anatomy.json` mispath incident (2026-10-12 16:07).** One sweep was launched without arguments and
   wrote 18 routes to `browser/anatomy.json` with no screenshots; it was stopped, its output preserved at
   `/tmp/sweep-mispath-18.json`, and the run restarted with explicit `anatomy/superadmin.json` + shots
   directory. Do not merge that file into the register — it is a different schema generation.
8. **Never covered (state honestly in any report):** physical devices (all UI evidence was
   **emulated** headless Chromium at synthetic viewports), backend authz at endpoint level beyond
   UI-reachable paths, load/performance under concurrency, i18n/localization, accessibility beyond
   colour contrast (screen-reader, focus order), and any page behind a credential the seed does not
   create. No claim of "all bugs found" was or is made.

---

## 5b. Recovery after a sandbox re-clone (do this first)

The sandbox has re-cloned the repository once already. Symptoms: `git log` shows `801245b` as HEAD, your
audit files are still on disk but untracked, `git cat-file -e <your-sha>` fails, the reflog shows only
the clone, and `git ls-remote origin <branch>` still shows your last **pushed** commit. Then:

```bash
cd /home/user/HOPEFX-AI-TRADING
git add -A audit-2026-10 && git commit -m "audit: re-commit audit outputs after workspace re-clone"
git fetch origin arena/ba94b376-hopefx-ai-trading
git rebase FETCH_HEAD            # keep YOUR versions on conflict (they are the newer measurements)
git push origin arena/ba94b376-hopefx-ai-trading
```

Conflict files seen last time: `FINDINGS.md`, `HANDOVER.md`, `anatomy/superadmin.json`,
`browser/anatomy.mjs`, `browser/drilldown.mjs` — in every case the local (newer) version was the correct
one. Nothing gitignored survives either (`.venv/`, `frontend/node_modules/`, `browser/node_modules/`,
`.env`, `hopefx.db`, `static/`, all of `/tmp`), so §5 has to be re-run from the top.

---

## 5. Environment rebuild recipe (verified pieces)

```bash
# 1. Python deps (CI set) — resilient: drops packages that cannot build, retries
python3 -m venv .venv && bash /tmp/pipall.sh        # /tmp/pipall.sh re-created below if missing
# 2. Frontend (backend serves static/ — vite outDir is ../static)
cd frontend && npm ci && npm run build || npx vite build
# 3. Dev .env + users (superadmin / admin / trader)
python3 scripts/bootstrap_dev.py
# 4. Backend
APP_ENV=development RATE_LIMIT_DEFAULT_ENABLED=false \
  .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8000
# 5. Headless browser (npm-shipped chromium + AL2023 libs, no apt needed)
cd ../hopefx-audit/browser && node extract.mjs   # brotli -> /tmp/{al2023,fonts,swiftshader}.tar
tar -xf /tmp/al2023.tar -C /tmp/al2023 && tar -xf /tmp/fonts.tar -C /tmp/fonts
LD_LIBRARY_PATH=/tmp/al2023/lib node smoke.mjs   # expect HeadlessChrome/153 SMOKE_OK
```

## 6. Ground rules that still apply

Auditing + isolated harnesses/reproductions only. No merge, deploy, retrain/promote, no real-money
trading. Existing working files and uncommitted work preserved. Files in this directory are audit
output, not production fixes; proposed fixes stay separate (§5 of the spec).

**Superseded 2026-10-13, by the user's own instruction** ("fix them too never leave pre existing issues
or problems fix them" / "continue fix everything u listed once and for all"): findings are FIXED, not
only reported. Fixes land under `frontend/` and `api/` on `arena/ba94b376-hopefx-ai-trading`, with the
report and the fix kept distinguishable — the register row says which of the two a finding got, and no
fix is claimed without either an injected defect that proves the control can fail or a measurement.
Still excluded: merge, deploy, retrain/promote, real-money trading, deleting routes or findings.

## 6b. Which census artifact may be quoted

`browser/contrast-rendered.mjs` writes one JSON per pass; a pass is evidence only when the file is
finished (`finishedAt` present) **and** the build it measured is the build being discussed. The audit
keeps the files in `/tmp`, which does not survive a reset — so a claim that matters is copied into the
register when it is made, with its build stamp.

| artifact | theme | build | quotable |
|---|---|---|---|
| `light97g.json` | light | #6 13:17:35Z | yes — 96/96, 6,626 elements, 0 live |
| `light97h.json` | light | #7 14:02:06Z | yes — 96/96, 6,709 elements, 0 live, 6 animating pinned, wildcard measured=10 |
| `dark97g.json` | dark | #6 13:17:35Z | yes — and it is the **pre-F-126** pass: `/reliability` + `/system-reliability` live at 4.16 |
| `dark97h.json` | dark | #7 | **NO — partial, 13 pages** (the walk was stopped when the sweep landed) |
| `light97i.json` / `dark97i.json` | both | #8 14:35Z | the pair in flight; the dark half carries the F-126 acceptance check |

A census is a *pass over a build*, not a property of the code: build #8 changed ~40 frontend files, so
no earlier census measures it and none may be quoted as if it did.

### 0.18 2026-10-16 checkpoint (ninth) — every traded symbol has a long history now, and the run says which kind it is

Owner directive (2026-10-16, new): *"everything all symbols that is available in the platform should be
able to be back tested with history long history, including gold long history ... maybe 50 years back if
some simple way more than that"* — and, in the same breath, that **every page which shows symbols must
show all of them**.

**What was measured first.** The platform trades **17** symbols (`api/trading.py::_SYMBOL_CATALOGUE`;
`tests/unit/test_multi_symbol_universe.py` already fails if the backtest universe map drifts from it).
Exactly **one** of them could produce bars on a host without Yahoo: gold, `data/XAUUSD_50Y.csv`,
**15 197 bars, 1968-01-01 → 2026-04-01 — 58.25 years**. The other sixteen resolved through yfinance and
either failed or fell to `_synthetic_ohlcv_smoke` behind `smoke=True`: a bare GBM curve with no
instrument identity, no calendar that belongs to the instrument, and no label on the result. So the
owner's sentence was true of one instrument. The reply was honest about it (`symbols_ok: 1` with
sixteen `symbols_failed`) — the gap was capability, not truthfulness, which is why nothing had caught it.

**What now exists.** `backtesting/symbol_history.py` — one resolver, three kinds of history, and a
provenance record that travels with the bars. The three kinds are **not** interchangeable:

| kind | when it is used | reported as |
| --- | --- | --- |
| `repo_csv` | committed bars in this checkout (gold today) | `synthetic: false` |
| `provider` | yfinance answers — the call the engine already made | `synthetic: false` |
| `generated` | neither of the above, and the caller permitted a model | `synthetic: true`, `"MODEL, not market"` in `detail` |

* **Coverage, asserted in both directions.** Every symbol in the trading catalogue has an anchor and
  every anchor names a traded symbol (`INSTRUMENT_HISTORY` == the catalogue, **17**, drift-guarded the
  same way the universe map is). **33** further instruments live in a separate `EXTENSION_HISTORY`
  (**50 servable**), so the library is usable without pretending the platform trades them.
* **Span is the calendar, not a bar count.** The modelled path runs from the instrument's inception to
  today, so a 50-year request is 50 years: **49.99** for EUR/USD from its 1976 float. A 200-year request
  for Bitcoin still starts **2010-01-04** — inception is a refusal boundary, not a detail.
* **`years` is the caller's window on every path, including the committed one.** Gold asked for 100 years
  is served the whole file (**58.25 years, 15 197 bars, 1968 → 2026**); asked for 25, it is served 25
  (a tail of the same frame). Serving 58 years to a request for 3 would be mislabelled rather than
  generous, and the two paths would disagree — which is why the window contract is pinned by its own
  test.
* **Determinism.** Seeded by `SHA-256(symbol:timeframe)` and not by the requested span, so a 5-year
  request is a *slice* of the 50-year frame: two backtests of one market cannot disagree about the same
  year. OHLC invariants hold by construction (`high >= max(open, close)`, `low <= min(...)`), and a
  50-year series generates in **0.1 s**.
* **Honesty at the boundary.** `allow_generated=False` **refuses** (`HistoryUnavailable` → engine
  `RuntimeError`) rather than substituting; `provenance_is_measured()` is the single predicate a ranking
  or promotion path reads; the engine's report carries
  `history.{measured_symbols,modelled_symbols,measured_all,evidence_eligible,caveat}` and the
  `/api/backtesting/multi-symbol` response carries
  `history_{measured_symbols,modelled_symbols,evidence_eligible,caveat}`, so a client cannot read a
  modelled run as market evidence even by omission.
* **Surfaces.** `GET /api/trading/symbols` (and `/symbols/search`) now carry `history_years`,
  `history_start_year`, `history_source`, `history_is_measured`, `history_note` for **all 17** — the
  listing cannot be a subset, and each row says whether its history is committed, provider-reachable or
  modelled, with the years.

**The test that had to change — and why this is not re-softening.**
`test_all_symbols_failing_returns_an_honest_report_not_a_crash` stubbed `fetch_ohlcv` to raise and
asserted every symbol failed. With the directive, a symbol with no committed file and no provider runs on
labelled model history, so "every symbol failed" is now precisely the `allow_generated=False` case (the
mode a promotion path uses). The test drives that instead — two provider-only pairs with the provider
stubbed down — and its intent is untouched: no crash, `pooled_sharpe_se` is None, gate False. It is also
*faster* than before, because nothing trains.

| Check | Result |
| --- | --- |
| `tests/unit/test_every_traded_symbol_has_a_long_history.py` (new, 21 tests) | **21 passed** — coverage both directions, 17/17 resolve with no network, gold ≥ 55 y *measured* when more than the file holds is asked for, 25 years when 25 are asked for, refusal without generated history, provider driven both ways, reproducibility + slice equality, inception, unknown anchor, unsupported timeframe, and `/api/trading/symbols` carrying history for all 17 |
| `tests/unit/test_multi_symbol_universe.py` | **19 passed** — was `1 failed, 25 passed` before the test repair (the stub path no longer exists) |
| the four coverage-gate suites | **117 passed** together with this pass's gate edit |
| `scripts/pre_commit_coverage.py backtesting/symbol_history.py` | **OK 81% ≥ 80%** |

**The gate's own discovery, again.** `pre_commit_coverage.py backtesting/symbol_history.py` first
reported **TIMED OUT, so no number was produced** — its pairing resolved `test_multi_symbol_universe.py`
(a file that imports the module) and that suite drives the real engine, an XGBoost fit inside the bounded
module budget. The pairing is now explicit and focused, exactly as `ai/hub/capabilities.py` already is,
with the measurement written into the comment beside it: **81%**.

**Two pre-existing reds this pass surfaced, both in pairings the coverage gate had never run (F-190, F-191).**
Committing the long-history work also staged `api/trading.py`, and the per-module coverage gate pairs a
module with every test file that *imports* it — which had never happened for this file. Two reds fell out,
both reproduced at `874d0ad` in a detached worktree before anything was changed:

| Red | Measured | Cause | Repair |
| --- | --- | --- | --- |
| `tests/unit/test_graphql_orders_are_gated.py` — **16 failed / 21 passed** without `REDIS_URL`, **37 passed** with it | every failure `"Authentication required"` | `auth/service.py::_TokenBlacklist.is_revoked` raises `TokenRevocationUnavailable` when the store cannot answer — deliberate, since `False` would accept a token another worker revoked — and the GraphQL auth helper turns that into "not authenticated". The tests mint a fresh token and expected it to be accepted: they depended on the machine's Redis. **Fourth ambient-environment trap in this pass.** | an autouse fixture gives the check a deterministic answer for a freshly minted token — the same double `tests/unit/test_gateway_auth.py` already uses — so the suite passes in both environments; real revocation stays covered by the pentest, the fail-closed session tests and the blacklist's own module |
| `test_bug_fixes_session3.py::TestSocialFeedFixes::test_leaderboard_raise_from_exc` — **1 failed** | identical in-tree and at HEAD | it asserted `raise HTTPException(status_code=404, detail="Trader not found") from exc`, but that 404 sits **outside** any `except` block, where `from exc` is a NameError rather than B904 compliance; the chaining the rule wants is present on the two 503s beside it | the test now asserts the meaning: both storage-unavailable raises chain `from exc`, the not-found answer is a plain 404, and `from exc` is absent from that line → `89 passed, 1 skipped` |

The gate's verdict for the pass, for the record: `api/trading.py` **DEBT 62%** (recorded),
`api/backtesting.py` and `backtesting/multi_symbol_backtest.py` **DEBT / timed out** (recorded),
`backtesting/symbol_history.py` **OK 81%** — and, after the two repairs, **no test failures in any
pairing**.

**Live confirmation — the same code, served by a real API process on the committed tree.** A staging
instance was started the way this pass always does (`uvicorn app:app` on `127.0.0.1:8012`, cwd the
repository, `REDIS_URL` exported from `.env`, `APP_ENV=development`,
`RATE_LIMIT_DEFAULT_ENABLED=false`), logged in as the bootstrap superadmin
(`POST /api/auth/login` → 200), and driven through the two endpoints this work touches. (A first call hit
the startup gate — `503 {"detail":"Server is starting up. Please retry in a few seconds."}` — which is the
gate working, not a fault; the probe waits and retries.)

| Call | Answer |
| --- | --- |
| `GET /api/trading/symbols` | **200 — 17 rows, every traded symbol**, each with `history_years` / `history_start_year` / `history_source` / `history_is_measured` / `history_note`: **XAUUSD 58 y from 1968, `committed:XAUUSD_50Y.csv`, measured**; EURUSD/GBPUSD/USDJPY/USDCHF/AUDUSD/NZDUSD/USDCAD 50 y from 1976, US30/US500 50 y from 1976, UKOIL/USOIL 40 y from 1986, NAS100 41 y from 1985, XAGUSD/XPTUSD 58 y from 1968, BTCUSD 16 y from 2010, ETHUSD 11 y from 2015 — all `provider-or-model` and labelled as such |
| `POST /api/backtesting/multi-symbol {symbols:["EURUSD"], years:3, smoke:true}` | **201** — `symbols_ok: ["EURUSD"]`, `history_modelled_symbols: ["EURUSD"]`, `history_measured_symbols: []`, `history_evidence_eligible: **false**`, caveat *"1 of 1 symbols ran on MODELLED history (EURUSD): this run exercises the pipeline and is not evidence about those markets"* |
| `POST … {symbols:["XAUUSD"], years:3, smoke:true}` | **201** — `history_measured_symbols: ["XAUUSD"]`, `history_modelled_symbols: []`, `history_evidence_eligible: **true**`, `history_caveat: null`; the saved report's per-symbol record reads `kind=repo_csv, synthetic=False, rows=782, years=3.0, 2023-04-03 → 2026-04-01` — i.e. the **window contract** live: 3 years asked for, 782 bars, not the file's 15 197 |
| `POST … {symbols:["XAUUSD","EURUSD"], years:3, smoke:true}` | **201** — `measured_symbols: ["XAUUSD"]`, `modelled_symbols: ["EURUSD"]`, `measured_all: false`, `evidence_eligible: **false**`, caveat naming EURUSD; per-symbol provenance `XAUUSD: repo_csv, 782 rows` and `EURUSD: generated, 785 rows`. The engine's own summary logged `HISTORY: 1 of 2 symbols ran on MODELLED history (EURUSD)…` at WARNING beside the gate line |

The staging instance was then stopped. Its SIGTERM shutdown re-latched the shared kill switch, as every
stop in this session has; the dev instance on `:8000` already carried that latch and was left alone.

**One legacy artefact, stated rather than implied:** `backtest/results/multi_symbol_report_extended.json`
was written by an older run (its seven rows carry no `data_provenance`), so a reader of that file sees
`kind=None`. The engine populates it on the next extended run; until then the file is a record of the
run that produced it, and its `history` key is absent for exactly that reason.

### 0.19 2026-10-16 checkpoint (tenth) — every page offers every traded symbol, and the price channel can send them

Owner directive (2026-10-16, second half): *"every page that shows symbols should show ALL symbols, not a subset"*.
§0.18 built the long history; this is the page-side half of the same sentence, plus the two defects the work
uncovered underneath it.

**What was measured first (F-192).** `api/trading.py::_SYMBOL_CATALOGUE` trades **17** instruments.
**Seventeen** frontend files each held their own literal array of **4–12** of them — and a *different*
subset each. (This is the ratchet's own measurement, run against `0c1d664` in a throwaway worktree:
`17 hardcoded symbol list(s), baseline 0`, exit 1. Hand-greps had said "sixteen, five to eight"; the
instrument is the authority.)

| file | offered | of 17 |
|---|---|---|
| `pages/Trade.tsx:55` | 12 | its own comment: *"Oil/indices (USOIL/NAS100/US30) use non-standard tickers and are **intentionally excluded here until their slash-mapping is handled**"* — that mapping is F-194 below, so the exclusion was a workaround for the spelling bug |
| `pages/Watchlist.tsx:40` | 10 (compact) | could not watch seven |
| `pages/ResearchPage.tsx:163` · `pages/ReplayPage.tsx:199` | 8 · 7 | — |
| `pages/PriceAlerts.tsx:73` | 6 | could not alert on eleven |
| `pages/PatternDetector.tsx` | 6 + a `GOLD_SYMBOLS` mount guard | — |
| `pages/AIChartDashboard.tsx` | 6 (grid) | — |
| `features/chart-bot/components/CoreChart.tsx` | 6 | — |
| `components/panels/OrderEntryForm.tsx` | 5 (`FALLBACK_SYMBOLS`) | a symbol was tradeable only if a tick had already arrived for it |
| `components/panels/LivePriceTicker.tsx` | 5 | a price arriving for anything else was stored and never shown |
| `pages/Dashboard.tsx` | 6 (`WATCHED_SYMBOLS`) | printed "N of six of them" as if six were the market |
| `pages/SocialFeed.tsx` | 5 + `All` | filter hid posts about eleven instruments |
| `pages/Trading.tsx:41` · `pages/StrategyBuilder.tsx:24` · `settings/types.ts:270` | 6 each | — |
| `pages/ABTesting.tsx:133` · `pages/CustomIndicators.tsx:265` | 4 each | — |
| `pages/LandingPage.tsx` | 6 | of the public socket's **8** — USD/CHF and AUD/USD were dropped from the front page |

Nothing caught it because a hardcoded list looks exactly like a deliberate one.

**Two real defects were underneath it, not caused by it.**

* **F-193 — the price channel could not send five of the seventeen.** `api/ws_live.py::_SYMBOLS` (what a
  browser can receive) held **12**: US30, US500, NAS100, USOIL and UKOIL were fetched, validated, cached and
  never broadcast. The moment the pages offer the whole catalogue, five tiles would read "No feed" for ever
  on a healthy feed. The test that exists to catch exactly this had been comparing **12 of the feed's 15**
  configured symbols — its parser was `^    ([A-Z]{6,8}):`, which cannot match `US30`, `NAS100` or `USOIL`
  (digits, or fewer than six letters). `config/multi_source_feed.yaml` was itself missing **US500** and
  **UKOIL**; `api/trading.py::_YF_TICKER_EXTRA` already records why they carry no Yahoo ticker (the futures
  are delisted; `ES=F`/`BZ=F` are a different instrument).
* **F-194 — three copies of the symbol-spelling rule split `NAS100` into `NAS/100`.**
  `lib/utils.ts::toSlashSymbol`, `hooks/useInstrumentSpecs.ts::toSlashPair` and
  `hooks/useWebSocket.ts::normaliseSymbol` all tested `length === 6` alone. The server's rule has always
  been `len == 6 and s.isalpha()` (`api/ws_live.py::_to_slash` documents `US30 -> US30`, *"index — no pair
  structure, left alone"*). With all pages offering the whole catalogue this would have keyed Nasdaq under a
  symbol the platform never publishes — in the order ticket, the alerts picker and the position-row links.
  No test pinned any of the three copies.

**What changed.** The universe now has **one declaration**:
`frontend/src/hooks/useTradeableSymbols.ts` reads `GET /api/trading/symbols` (React Query key
`['trading','symbols']`), keeps the 17 catalogue tuples as its offline fallback, and reports
`source: 'server' | 'builtin'`, `failed`, `loading` and per-row history columns (from §0.18's
`history_*` fields — the AI chart chip tooltips now read "measured history" or "58y model history" from the
server, not from a comment). Seventeen files render it (options, chips, filters, the watched strip); pages
that need another spelling derive it (`toUnderscore`) instead of typing a literal. `_SYMBOLS` carries all
17 with `_DEPTH_SPREAD_MAP`'s spreads; `_YF_SYMBOL_MAP` maps the three indices to the **indexes themselves**
(`^DJI`/`^GSPC`/`^NDX`) and leaves the oils blank, same rule as `XAU/USD`; the feed config gains `US500`
(`^GSPC`/`SPX`) and `UKOIL` (blank yfinance, `BRENT/USD`).

**The control.** `scripts/frontend_symbol_source_ratchet.py` + `docs/FRONTEND_SYMBOL_SOURCE_DEBT.json`
(baseline **0**) refuse any literal array of four or more symbol strings outside the two files a test pins
to a server authority, with `--selftest` proving the scanner can see a violation. Its first cut matched
slash pairs only — so `Watchlist.tsx`, whose ten symbols are compact, was invisible to it; the rule now
reads a six-letter code ending in a currency suffix as a pair, and
`tests/unit/test_the_frontend_offers_every_traded_symbol.py` fails if that is removed. Wired as the
`frontend-symbol-source-ratchet` pre-commit hook.

**Live proof** (staging `uvicorn app:app` on 127.0.0.1:8012, cwd repo, `REDIS_URL` from `.env`,
`APP_ENV=development`, `RATE_LIMIT_DEFAULT_ENABLED=false`, bootstrap-superadmin login **200**; the first
probe answered **503** while the startup gate was closed, and readiness opened ~15 s later — that is the
gate working):

| Call | Answer |
| --- | --- |
| `GET /api/trading/symbols` | **200, 17 rows**, every one carrying `history_years`/`history_start_year`/`history_source`/`history_is_measured`/`history_note` — XAUUSD `58y from 1968, committed:XAUUSD_50Y.csv, measured:true`; US30/US500 50 y from 1976; NAS100 41 y from 1985; USOIL/UKOIL 40 y from 1986; the rest provider-or-model |
| `GET /api/trading/symbols/search?q=NAS` | **200 → `['NAS100']`** — the search route returns the code un-mangled (the old frontend rule would have asked for `NAS/100`) |
| `api/ws_live._SYMBOLS` / `_broadcastable_symbols()` | **17 / 17**, and *"catalogue symbols the channel cannot send: []"* |
| `GET /api/public/prices` | **200 — `count: 0`, `symbols: 8`** (`XAU_USD … AUD_USD`), matching `api/ws_public.py::PUBLIC_SYMBOLS` exactly; zero prices because this host has no market-data provider, which is itself reported rather than filled |
| feed log during the run | the new tickers really are attempted: `YFinanceSource[^GSPC]`, `[^NDX]`, `[^DJI]` → `MultiSourceFeed[US500/US30/NAS100]: circuit OPEN for 'yfinance' after 7 failures`; `OHLCV yfinance: no valid configured fallback for XAUUSD — leaving data unavailable` → the engine discards the flat synthetic bars instead of feeding zero-range features |

The instance was then stopped (SIGTERM re-latches the shared kill switch — the dev `:8000` server has carried
that latch since §0.16; clearing it is `POST /api/superadmin/nuclear/resume`, 2FA, intentionally not done here).

**Checks actually run (this slice)**

| command | result |
| --- | --- |
| `npx tsc --noEmit` | **clean** (17 converted files + the new hook) |
| `npx vitest run src/test/symbol_universe_on_every_page.test.tsx` | **6 passed** — the spelling table, the 17-row fallback, a *partial* catalogue rendering exactly that partial list, the fallback on a failed call, and the order ticket offering all 17 |
| `npx vitest run` (the whole frontend suite) | **4482 passed, 24 skipped, 0 failed** (283 files passed, 3 skipped, RC=0, 564 s). The first run of this suite in the slice reported **16 failures in 5 files**, and every one belonged to the same class: four harnesses (`ported-pages`, `data_age_visible`, `watchlist_live_row_tdz`, `pattern_detector_uses_servable_timeframe`) rendered pages **without the query client the app mounts** — React Query throws on a page that reads the catalogue — plus one test that had pinned the spelling *limitation* (`toSlashPair('NAS100') === 'NAS/100'`, commented "six chars — documented limit"). Repaired by mounting the pages the way the app does and by asserting the rule the server has always had; that is a behaviour change, so it is stated as one, not dressed as a harness tweak |
| `npm run build` (`tsc --noEmit && vite build`) | **clean** — 5.07 s, PWA precache 113 entries; `static/` is gitignored so the shipped bundle is not committed |
| `python scripts/gate_evidence.py --check` | **47 gates · 47 proven able to fail · 0 unproven** (the new hook needed a hand-written `[[gate]]` row — never `--generate` — with the pre-repair refusal quoted as its evidence) |
| `python scripts/correction_register.py --write` then `--check` | **document agrees** (105 · OPEN 2 · PARTIAL 6 · OWNER 5 · FIXED 92); the regenerated block carries the two figures that moved on their own: 460 → **470** token-reading utilities, and the shipped model 111 → **112** days old |
| `pre-commit run --files <43>` (venv on PATH) | **RC=0**, 28 hooks Passed / 0 Failed. The first attempt failed three hooks and **none of it was real**: `ruff (legacy alias)` found a genuine `N811` in the new test (fixed), while the coverage gate and the register hook both ran under `/usr/bin/python` ("No module named pytest") because the shell had no venv on PATH — the register's "measured" line differed from its document only because a different interpreter measured it |
| `python scripts/frontend_size_ratchet.py --check` | **RC=0**, 1231 unreachable sizes (baseline 1231) — my first cut of the AI-chart chip row used `gap-1.5 px-4 py-2` and moved this file 32 → 35; the row uses the role tokens (`gap-s1 px-bar-x py-bar-y`, `px-chip-x py-chip-y`) |
| `pytest tests/unit/test_every_page_symbol_is_broadcastable.py` | **13 passed** (was 1 failed / 9 passed with the deleted literal) |
| `pytest tests/unit/test_the_frontend_offers_every_traded_symbol.py` | **9 passed** |
| the three together with `test_instrument_specs_match_the_frontend.py` | **36 passed** |
| `pytest test_ws_live_symbols.py test_change_pct_baseline_is_never_a_seed.py test_chart_analysis.py test_bug_fixes.py test_bug_fixes_session3.py` (no `REDIS_URL`) | **266 passed, 1 skipped** |
| `pytest tests/unit/test_frontend_*.py` + the symbol suites | 3 failed / 244 passed — see below, all three pre-existing |

**Recorded, not repaired (F-195/F-196/F-197 — rows 100–102 of the register)**

* `api/trading.py::get_regime_status` answers with a regime computed from **gold futures for whatever symbol
  was asked for**: its inline `_YF_MAP` maps `XAUUSD → GC=F` and then `_YF_MAP.get(symbol_norm, "GC=F")`, so
  `?symbol=UKOIL` is gold futures with nothing in the response saying so. Six other modules already carry the
  corrected rule and the same file records it 1,200 lines above.
* `api/online_learner.py::_fetch_bars` still maps `XAU_USD`/`XAUUSD → GC=F`; `api/ml.py` labels an
  unrecorded symbol `"GC=F (XAU/USD)"`.
* `tests/unit/test_frontend_semantic_colours.py` → **2 failed at `0c1d664`, reproduced in a detached
  worktree** (`KeyError: '#f43f5e'` in the palette lookup; `skipped_attribute` empty so the role assertion is
  vacuous). A colour gate that reports `0 changes` while its palette lookup throws is measuring less than it
  says. **Pre-existing, not a regression from this slice.**

**What is left of Directive E**: item 3 (extend the AI hub's intelligence, with the bops repo as
grounding), item 4 (an animated 3D AI-hub background), item 5 (turn written narrative into computed display
surfaces), item 6 (raise every page to operating-system grade).

### 0.20 2026-10-16 checkpoint (eleventh) — the AI core can now reach the models, and both carried data defects are closed

Continues §0.19. Its three *Recorded, not repaired* bullets are the first three items below, in the same
order, and all three are now closed with negative evidence.

**The pass in one line:** G01's dispatch path went from *a 503 by construction* to *an end-to-end
dispatch proven at the transport*, the signal engine / ML model / RL agent stopped being capabilities the
AI core could not see, `/ml/health` stopped reporting a verdict without its evidence, and the two
wrong-instrument defects (`GET /api/trading/regime`, `api/online_learner.py::_fetch_bars`) are gone —
each proven by tests that were run against the pre-fix code in a detached worktree and watched to fail.

**1. G01 — the four AI-core job routes (F-198).** `api/ai_core_jobs.py`'s four routes each called
`RunnerClient()` with no arguments, so every one of them took the constructor's deliberate no-endpoint
default: `GET /catalog`, `GET /{job_id}`, `POST ""` and `POST /{job_id}/cancel` could only ever answer 503,
and the refusal was a bare "the AI job runner is not configured" that never said which setting would unblock
it. Now one reviewed resolver (`ai/job_runner_client.runner_endpoint()` / `runner_client()`) reads and
validates the environment and is injected as `Depends(_runner_resolver)` — a **resolver, not a client**,
because a dependency that builds a client runs before the handler and would construct one on requests the
verifier refuses before dispatch.

The second defect in the same fix was found by the acceptance test, not by review: the first version of that
dependency raised `HTTPException(503, detail=<named reason>)` itself, and each route's own `except Exception`
caught it and rewrapped it into `"job runner unavailable: HTTPException"` — a surface built specifically to
name the knob answered with the name of an exception class. The resolver now returns the reviewed factory
unchanged, and the routes' existing `except RuntimeError` maps `RunnerNotConfigured` to 503 with the message
intact.

`tests/unit/test_external_runner_remains_disabled.py` gained the acceptance half of its own gate: configured
endpoint + secret with the **transport** faked (not the client), so everything from the environment variable
to the socket is shipping code — asserting the URL (`https://runner.internal:8443/v1/jobs`), the
`X-Runner-Secret` header, an HMAC recomputed independently over the sent body, and that the body's
`parameters` are the verified kit's. Unset ⇒ 503 naming `AI_JOB_RUNNER_URL`; secretless ⇒ 503 naming
`AI_JOB_RUNNER_SECRET`. Twelve stale monkeypatches across two test files were re-pointed to the new seam —
never reverted to four `RunnerClient()` calls, which is the defect. **79 passed, 0 failed** (was 10 failed /
67 passed).

**2. Model Intelligence — the door the models did not have (F-199).** Measured before writing anything: the
department table declared 12 departments and ~60 actions, and **not one of them named a signal, a model, an
inference or a policy**, while all three capabilities existed, were tested and were exported over HTTP. The
AI core could backtest a strategy and could not answer whether the production model was loaded.

New department `model_intelligence` with three READ_ONLY actions: `signal_status`, `model_status`,
`rl_status`. Their handlers *delegate* — `ml/runtime_status.py` is where the `GET /ml/rl/status` composition
was **moved** (not copied), so the route and the agent cannot report different numbers, and `GET /ml/health`
now reads the engine through the same `production_model_status()`. READ_ONLY is structural, not a label: an
AST assertion fails if the module ever calls a train/promote/predict/write function, which matters because
`ai/agent/sweep.py` invokes a department's read-only actions **on a timer**.

Four new awareness watchers make the department notice rather than only answer, with severities that are
measurements: `model_not_loaded` (critical), `model_stale` (critical when the engine is *blocking* on it,
warning while it still serves), `signal_phase_unready` (**info** when all four phases are dark — a box with no
ML stack — and **warning** when the pipeline is partly up, because a warning on every pass is how operators
learn to ignore warnings) and `rl_agent_untrained` (info). Recorded while writing them: the four phase stores
really do use four different readiness keys — `is_ready`, `fitted`, `ready`, `active` — now in one mapping
pinned by a test, because a rename would otherwise leave the watcher reporting a permanent phantom outage.

**3. `/ml/health` reported `degraded` and dropped the evidence (F-200).** Live: `{status: "degraded",
model_loaded: true, stale_model: null}` while the engine's own dict carried `stale_model: true`,
`model_age_days: 111.54`, `model_max_age_days: 30.0`, `stale_model_block: true` and the drift counters.
Twelve fields are now declared and mapped, each defaulting to a "not measured" value on the fallback path
rather than a healthy-looking one. `active_model_path` is deliberately **not** included: it is an absolute
path under the install root — the leak `_relative_model_dir` was introduced to prevent two routes away.

**4. F-195 — `/api/trading/regime` answered about gold for whatever was asked.** Its inline `_YF_MAP`
(`XAUUSD → GC=F`, then `.get(symbol_norm, "GC=F")`) meant `US30` (absent from the copy) and *every*
unrecognised symbol — `GER40`, a typo like `US300` — returned a regime computed from **gold's** bars, while
the entries it did hold mapped the indices to the `ES=F`/`NQ=F` futures the feed config records as delisted.
Now one reviewed resolution: `_yf_ticker_map()` (the config is the authority, as it already is for
`/api/ohlcv`), the config's index tickers (`^DJI`/`^GSPC`/`^NDX`), and — for an instrument the config blanks
on purpose (spot metals, oil) — the platform's own committed history via
`backtesting.symbol_history.load_history(..., allow_generated=False)`, labelled in the response
(`data_source`, `data_interval`, `data_note` with the ATR-band caveat). An unconfigured symbol now returns
`fallback` with 0 bars instead of another instrument's regime.

**5. F-196 — the online learner fitted on COMEX futures for spot gold.** `_fetch_bars` held its own
`ticker_map` (`"XAU_USD": "GC=F"`) and defaulted to `ticker_map.get(symbol.upper(), symbol)`, i.e. handed an
internal name to Yahoo as a ticker. Both paths end with `partial_fit(bars)` training a model that keeps this
instrument's name, counters and persisted path while its coefficients come from another market. It now
delegates to `_yf_ticker_map()` and **refuses** with a named 502 for both cases (Yahoo does not serve it; the
platform does not trade it). The `api/ml.py` model card no longer labels an unrecorded symbol
`"GC=F (XAU/USD)"`. Found on the way: the handler's `yf.download` was **blocking the event loop** — the
`partial_fit` beside it was already offloaded — and now goes through `run_in_executor` too.

**6. F-197 — the semantic-colour instrument (closed, third of the §0.19 bullets).** The palette assertion is
re-derived instead of freezing a retired literal (bear was retuned to `#f54966`/`#c22f2f`), and the decaying
real-tree assertion is replaced by four planted controls. Found while repairing it: `scan()` and
`apply_changes()` were **one rule written twice** and had diverged — the report printed *0 changes* while the
writer rewrote a lookup key into `var(--bull)`. Both now call one `verdict_for(...)`, and the writer only acts
on `"convert"`. `tests/unit/test_frontend_semantic_colours.py` → **32 passed** (was 2F/25P at `0c1d664`).

**OPENED, for the owner (F-201).** The deployed production model is **111.5 days old against a 30-day
staleness gate**, so the engine is refusing to serve it — `stale_model_block: true`, provenance
`2026-06-26T22:30:43+00:00`, and its own log line reads `STALE MODEL: advanced_oos.pkl was trained 111.5 days
ago (max=30.0 days)`. Every signal on this deployment is a fallback. The gate is a safety control working as
designed; the artifact it judges is what is old. **Nothing was changed**: retraining or promoting a model is
outside this agent's authority, and `MODEL_MAX_AGE_DAYS=0` would disarm a real check. The three options are
retraining (owner-run), accepting the fallback path here and recording why, or setting a reviewed maximum
age. The new `model_stale` watcher found this on its first real pass — it had been visible only in a log line
until F-199 gave it a surface.

| Command | Result |
| --- | --- |
| `pytest tests/unit/test_external_runner_remains_disabled.py test_a_job_carries_a_reviewed_kit_identity.py test_ai_core_jobs.py` | **79 passed** (was 10 failed / 67 passed after the seam moved) |
| `pytest tests/unit/test_model_intelligence_department.py` | **19 passed** (delegation by identity, planted failures, watcher severities both ways) |
| `pytest tests/unit/test_ml_runtime_status.py` | **12 passed** (planted tmp model dirs, Redis present/absent/raising, the relative-path rule) |
| `python scripts/pre_commit_coverage.py ml/runtime_status.py ai/departments/model_intelligence.py` | **96 % / 85 %**, both ≥ the 80 % gate |
| `pytest` — dept + awareness + ml + ai-core battery | **427 passed, 1 skipped** |
| `pytest tests/unit/test_regime_never_substitutes_another_instrument.py` | **9 passed** — and **9 failed at `b3e9ed4`** in `/tmp/wt-f195`, with the failure lines naming `['GC=F']` for `US30` |
| `pytest tests/unit/test_online_learner_uses_the_reviewed_ticker_map.py` | **4 passed** — and **4 failed at `b3e9ed4`** in `/tmp/wt-f196`; the refusal case shows the fit proceeding on the substitute |
| `pytest test_ci_runtime_invariant_fixes.py test_regime_*.py test_ml_regime_*.py test_parabolic_regime.py` | **204 passed** |
| `pytest test_online_learner*.py test_ml_online_learner.py test_ml.py` | **171 passed, 2 skipped** |
| **Live** `GET /api/ai-core/departments` | 200 · 13 departments · `model_intelligence` with its three actions, memory and awareness · `permissions_version` ends `+model-intelligence-2026-10-16` |
| **Live** `GET /api/ml/health` | 200 · `stale_model: true`, `model_age_days: 111.54`, `model_max_age_days: 30.0`, `stale_model_block: true`, `active_model_path` **absent** |
| **Live** `GET /api/ml/rl/status` | 200 · `{status: "idle", count: 1, model_dir: "ml/saved_models/rl"}` — unchanged shape after the composition moved |
| **Live** a real awareness pass | fires `model_stale` (critical) and `signal_phase_unready` (info); correctly silent on `model_not_loaded` and `rl_agent_untrained` |

**F-202, opened this pass — the coverage gate intermittently blocks `api/trading.py`.** The gate ran as part of the
pre-commit sweep below and failed on `tests/integration/test_record_routes_resolve.py::test_journal_route_answers_404_for_an_unknown_trade`
(`1 failed, 1099 passed, 13 skipped`). Re-running the identical gate command **on a pristine `b3e9ed4` worktree
reproduces the same single failure** (`1 failed, 1089 passed, 14 skipped`); a second in-tree run of the same command
returned `DEBT api/trading.py: 63% < 80%` and **RC=0**, and that test passes 6 of 6 when its file is run alone. So it is
pre-existing and order-dependent, roughly one run in two — the test's own comment already records the F-47 shape of
this ("observed failing 1 run in 3") and its guard catches only `503 Database unavailable`, which is not what the
reproducing order returns. Recorded rather than repaired: the fix belongs in the suite's cross-test state hygiene, and
narrowing the gate is the one repair that would be wrong.

**Frontend state, since the next pass starts there.** No frontend file was touched by this pass, and
`frontend/node_modules` finished reinstalling after the sandbox re-provision (`NPM-RC=0`), so the tree was
re-verified rather than assumed: `npm run build` → **tsc clean + vite built in 4.59 s**, PWA 113 precache
entries; and the six files §0.19 repaired/added (`ported-pages`, `data_age_visible`, `watchlist_live_row_tdz`,
`pattern_detector_uses_servable_timeframe`, `instrument_specs_from_server`, `symbol_universe_on_every_page`) →
**6 files, 68 tests passed in 15.5 s**. The **full** vitest suite has still not been re-run since §0.19 (it was
~9 minutes then); run it before quoting any suite-wide frontend number.

**Not done / still open.** Directive E items 3–6 are untouched by this pass (AI-hub intelligence grounded in
the bops repo; the animated 3D background; narrative → computed display surfaces; every page to
operating-system grade). F-201 waits on the owner; F-202 and F-203 are pre-existing gate defects with the
evidence above and are the natural first items of the next pass if the owner wants the gate itself clean. §5's rebuild recipe still applies, `.env` is still
absent, and the next pass should re-run the pytest *instrument* files (`correction_register.py --check`,
`doc_metrics.py --check`, `gate_evidence.py --check`, `build_remaining.py`) before quoting any count from
this section — they are the authority, not this table.

**The gate sweep, reported exactly.** `pre-commit run --files <23 changed>` with the venv on `PATH` (so the coverage
hook measures with an interpreter that has pytest): every hook **Passed**, and the only red is the per-module coverage
gate — on two conditions that are both **pre-existing and proven so**:

* `ai/departments/__init__.py` → `TIMED OUT, no number was produced (27 test files)`; the same command at `b3e9ed4`
  times out identically (`26 test files`). This is **F-203**, recorded this pass with the gate's own prescribed remedy
  (narrow the pairing, or measure the module alone). Not attempted here: it is a change *to* a gate, and it needs its
  own tests and a `GATE_EVIDENCE.toml` row.
* `tests/integration/test_record_routes_resolve.py::test_journal_route_answers_404_for_an_unknown_trade` → **F-202**,
  intermittent and order-dependent (1 run in ~2), reproduced at `b3e9ed4` with the identical command.

Everything else measured cleanly: `ml/runtime_status.py` **96 %**, `ai/departments/model_intelligence.py` **85 %**,
`ai/awareness/watchers.py` **91 %**, `ai/job_runner_client.py` **95 %**, `api/ai_core_jobs.py` **99 %**; `api/ml.py`
(32 %), `api/online_learner.py` (52 %) and `api/trading.py` (63 %) are recorded DEBT lines the gate does not block on.
A later run of the same sweep returned the *other* pre-existing red, which is what makes F-202 a coin flip rather than
a constant. **No gate was bypassed, no `--no-verify`, no `SKIP_COVERAGE_GATE`.** The repo has no `pre-commit` git hook
installed in this clone (`ls .git/hooks/pre-commit` → not found), so the sweep above was run by hand and is the whole
evidence for it.

### 0.21 2026-10-16 checkpoint (twelfth) — the journal contract now holds on a clean checkout, and the two carried gate defects are closed

**State at entry.** Branch `arena/340fc2bc-hopefx-ai-trading`, HEAD `5b21ab8` = remote tip at fetch time, tree dirty with
two files of the F-203 repair. The pass opened by finishing that repair, then went after F-202 — and F-202 turned out to
be mis-diagnosed in §0.20 in a way that changed the repair, so the diagnosis is corrected here and in `MC-22`.

**F-202 was not a coin flip.** §0.20 read it as "order-dependent, roughly one run in two" and pointed at cross-test
state inside one process. The variable is a **database file in the working tree**: with every `*.db` removed,
`pytest tests/integration/test_record_routes_resolve.py` fails **every time, alone** (`1 failed, 6 passed`) with
`sqlalchemy.exc.OperationalError: (sqlite3.OperationalError) no such table: trade_journal`, and it passes whenever an
earlier run has left a migrated file behind — which is why four consecutive gate re-runs all passed: each inherited the
file the previous one had created. `MC-22` records the rule this adds (delete the suite's working-tree state and run the
single file alone before blaming test order). Three defects were behind it:

* `api/journal.py` could only see the "no session" half of an unusable database — `_get_db()` returned `None` for that,
  which the module answers with `503 "Database unavailable"` — so a file that opens but has no schema raised inside the
  read and escaped as a raw driver traceback (500). `_DbSession` now maps a fault that means *the store could not serve
  the statement* onto that same 503 (logged, never returned: the driver text names tables and bound parameters), and
  lets `IntegrityError` through untouched so the routes keep answering 404/422 for their own domain.
* `/api/journal/export` selected from a table named `journal` that **no migration creates** and answered any read fault
  with `entries = []`, so every export was a silently empty file. It now reads `trade_journal`, refuses with 503, and
  takes its CSV header from `JournalEntry.model_fields` — the hardcoded list was the pre-F-49 shape, so symbol, side,
  prices and size would have exported as empty cells even once the read worked.
* `tests/integration/test_record_routes_resolve.py` did not own the schema it asserts against. `_schema_is_at_head`
  now runs the app's own startup migration (`core.startup_factories._migrate_or_refuse`, via alembic against the URL
  `database.connection`'s lazy `SessionLocal` is bound to, stamping when the objects exist without a revision) before
  it asks a route anything.

**F-203 closed.** The gate's three inline narrowings are one `_EXPLICIT_PAIRINGS` table;
`ai/departments/__init__.py` pairs its eight focused suites and measures **94 % ≥ 80 %** (was `TIMED OUT` over 26–27
files), `ai/hub/capabilities.py` **81 %**. `TestTheExplicitPairingsAreAPinnedList` pins the table **as data** — the
tests import the gate, never match its source text, and strip `COV_CORE*`/`COVERAGE_*` from child environments
(`tests/unit/test_coverage_gate_injections.py`: **24 passed in 6.36 s**).

**F-204 was found by the live proof, and it is the pass's real catch.** Booting the stack (`bootstrap_dev.py`, uvicorn,
and a Redis the sandbox did not have — `redislite`'s bundled `redis-server` 6.2.14, started with the generated
`REDIS_PASSWORD`, because the auth dependency fails **closed** without a revocation store and that control was not
touched) and then driving the journal over HTTP: `POST /api/journal/trades` for a plain note answered **500**, with the
route's own log line `create_entry error: (sqlite3.IntegrityError) FOREIGN KEY constraint failed` naming a `trade_id`
the route had *invented*. Invisible in tests because a `create_all()` database leaves SQLite's foreign-key enforcement
**off** while the app turns it on (`database/connection.py:253`). Repaired (`trade_id = supplied or None`; the row's own
`id` added to `JournalEntry` as the always-present key, which also restored the export's `id` column) and the unit
fixture now enforces foreign keys and seeds the `users`/`trades` rows they require.

**Evidence, exactly as run.**

* Touched-area subset (4 files): **39 passed, 0 skipped** — was 1 failed on a clean tree.
* The gate batch that blocked `api/trading.py` (the 50-file pairing): **1099 passed, 14 skipped, 0 failed**, run twice
  (clean tree, then with the leftover migrated file) — and `scripts/pre_commit_coverage.py api/trading.py` → **RC=0**,
  `DEBT 63 %` (the recorded, non-blocking line). `ai/departments/__init__.py` **94 %**: the F-203 timeout is gone.
* `tests/unit/test_the_journal_can_store_and_return_an_entry.py` **13 passed** (4 new).
* **Negative evidence at pristine `5b21ab8`** in a throwaway worktree: the same file alone on a clean tree fails with
  `no such table: trade_journal` (`1 failed, 6 passed`), and the four new unit tests fail there (`_DbSession` absent ×3,
  the export silently empty ×1).
* **Live, over HTTP, on the booted stack** (login → JWT → real Redis-backed revocation check): `404 Journal entry not
  found` for an unknown id, `200` export with the model's header, `401` anonymous, `201` create, the row present in the
  list with its `id`, and the export carrying it (`1,,XAUUSD,BUY,…`) — 8 behaviours, all four repairs confirmed at the
  network boundary rather than only through `TestClient`.
* Instruments: `doc_metrics --check` 13 documents / 40 figures / **0 drifted**; `gate_evidence --check` **47 / 47
  proven able to fail**; `REMAINING.md` **79 lines** (was 81) — **110 rows / 103 fixed / 7 not closed**; `ruff` clean
  on every file touched.

**Environment this pass left behind (for the next agent).** `.env` now exists (generated by `scripts/bootstrap_dev.py`,
which also initialised `hopefx.db` and seeded the dev users); **Redis is running** on `:6379` from
`.venv/lib/python3.11/site-packages/redislite/bin/redis-server /tmp/redis.conf` (mode 600, password = the generated
`REDIS_PASSWORD`), and the API server is running on `:8000`; the kill switch is **not** latched (`kill_switch.flag`
absent). The live proof left one clearly-labelled row in the dev journal
(`notes = "F-202 live proof row — export must carry this text"`) — it is the evidence for the create path and can be
deleted from the Journal page. `redislite` was installed from PyPI into `.venv`; it is a *test-environment* convenience,
not a platform dependency, and nothing in the repository depends on it.

**Still open, unchanged by this pass.** **F-201** (the shipped `advanced_oos.pkl` is 111.5 days old against a 30-day
staleness gate, so the engine refuses to serve it and every signal here is a fallback) waits on the owner — no model was
retrained or promoted and no gate weakened. The register's own list is untouched: **OPEN 2**
(`BALANCE-SOURCE-SPLIT`, `DENSITY-CANNOT-REACH`), **PARTIAL 6**, **OWNER 5** (including `MODEL-166-DAYS-OLD`, which is
the F-201 defect). Directive E items **3–6** remain the largest unstarted work (AI-hub intelligence grounded in the bops
repo; the animated 3D background; narrative → computed display surfaces; every page to operating-system grade), along
with the channel gateway and the connected-data assistant from §0.20. Frontend: `frontend/node_modules` is present but
the **full vitest suite has still not been re-run** (~9 min); do not quote a suite-wide frontend number without it.

---

### 0.22 2026-10-16 checkpoint (thirteenth) — the owner's newest arc, main and both open PRs are folded in, and the sandbox recycled mid-pass; the work was rebuilt and pushed

**State at entry.** Branch `arena/340fc2bc-hopefx-ai-trading`, HEAD `64b6e9f5b` (main + PR #386 + PR #385 already merged
locally, nothing pushed since `504f567`). The turn opened with two gate reds still to clear and closed with a push.

**What was repaired and added, in this order.**

* The last two reds from the 62-file sweep were cleared: the pinned kit identity digests in
  `frontend/src/components/ai/GovernedActionPanel.tsx` (a 40-hex source revision, a 64-hex tree digest and the inline
  handler/contract digests) carry the repository's `pragma: allowlist secret` with the reason, and the pre-commit
  sweep over all changed files went **RC=0, 24 hooks Passed**. `data_layer/quotes.py` measured **92 % ≥ 80 %** and the
  reader-registry surface gained the tests it never had (register → answer, unregister → no answer, a raising reader
  warns and is skipped, and an engine with no `get_last_price` returns `None` rather than raising out of the socket
  loop).
* The owner's newest arc — six commits, `f7c2cf580`…`636394ecb`, +1147/−10: `ai/media/{scene,supervisor}.py` (bounded
  animation contract and a fixed-renderer subprocess supervisor), `frontend/src/hooks/useVoice.ts` plus
  `voice_speech_ownership.test.ts`, four `docs/ai/` records, `docs/GATE_EVIDENCE.toml`, `ARCHITECTURE.md`, `CLAUDE.md`
  and `frontend/src/hub/AGENTS.md` — was merged (clean, zero conflicts).
* That arc failed the repository's own gates and was repaired rather than waived: `ruff` 8 findings (magic values in
  both modules, `SIM105`, `F841`), `detect-secrets` 2 real hits (`helm/hopefx/values.yaml:12` placeholder digest,
  `tests/unit/test_animation_supervisor.py:81` the value the child must not inherit), `docs_registry --check` 4 blocking
  (four documents on disk with no entry), and one coverage row. All four are green now: the bounds are **named
  constants** in `scene.py` and reused by the supervisor (`MAX_TITLE_CHARS`, `MAX_UNIT_CHARS`, `MIN_VALUES`,
  `MAX_VALUES`, `MAX_MAGNITUDE`, `ALLOWED_DURATIONS_S`, `_MP4_HEADER_BYTES`, `MAX_RENDER_TIMEOUT_S`), the kill uses
  `contextlib.suppress`, the unused capture became the assertion it was written as, both secrets carry the pragma,
  and the four documents are registered with owner `hacklove340` as interim custodian so the 196-unowned baseline did
  not grow. Verified: animation suites **18 passed**, `voice_speech_ownership.test.ts` **4 passed**, `npx tsc --noEmit`
  clean, `docs_registry --check` **0 blocking / 1 baselined**, `gate_evidence --check` **47/47**.
* **The coverage gate gained a verdict it was missing.** A module with no executable statements — a docstring-only
  `__init__.py` — was reported as `coverage could not be measured`, which sends the reader hunting a missing import
  that is not missing, and `ai/jobs/__init__.py` spent the **entire 180 s budget** before timing out, so adding a line
  to the AI jobs package docstring blocked a commit for three minutes and then failed it. `_documentation_only()`
  (AST-parsed) now answers `N/A … documentation-only module (no executable statements), so there is no coverage figure
  to produce`, is **not** recorded as debt, and is **not** measured: both modules answer in 0.6 s combined. A file that
  cannot be parsed returns False, so a syntax error still reaches the gate. `_EXPLICIT_PAIRINGS` gained
  `ai/media/scene.py` (its own suite loads it through `importlib`, which the import scan cannot see, so it measured
  60 % against the supervisor's suite alone) and the scene contract gained the `from_json` tests it never had — the
  raw-byte ceiling, duplicate keys, undecodable and incomplete bodies — taking it to **100 %**. Pins updated; gate
  suites **77 passed**.
* **Findings rows 110 and 111 were written**: **F-205** (the documentation-only-module gate block — FIXED) and
  **F-206** (the owner's arc's own gate reds — FIXED). `correction_register --check` still reads
  **105 tracked · OPEN 2 · PARTIAL 6 · OWNER 5 · FIXED 92 · document agrees**; `doc_metrics --check` **13 documents /
  40 figures / 0 drifted**. Next free row: **112**.

**Then the sandbox recycled mid-pass, for the third time in this programme.** Symptoms this round were exactly §5b's:
`git log` showed only the branch base (`a1e4036`), `git cat-file -t` failed for **every** commit made in this session,
the reflog held just the clone, `/tmp` was empty, `.venv` was gone (`frontend/node_modules` too) — and the working
tree was **intact**, including every uncommitted edit. The recovery recipe below is what worked and is the one to
reuse; §5b's older, narrower version is superseded by it.

```bash
cd /home/user/HOPEFX-AI-TRADING
git add -A && TREE=$(git write-tree) && git reset        # durable backup of the end state, as a git tree object
git fetch origin '+refs/heads/*:refs/remotes/origin/*' \
                 '+refs/pull/385/head:refs/remotes/origin/pr-385' \
                 '+refs/pull/386/head:refs/remotes/origin/pr-386'
git fetch --unshallow origin          # the re-clone is SHALLOW: merges fail "unrelated histories" without this
git reset --hard origin/arena/340fc2bc-hopefx-ai-trading
git merge --no-ff origin/main         # useApi.ts conflict -> keep the branch's 6-argument assistant signature
git merge --no-ff origin/pr-386       # useApi.ts:734 -> keep BOTH: kitCatalog/verifyJob AND jobCatalog/submitJob
git merge --no-ff origin/pr-385       # no conflicts
git read-tree --reset -u "$TREE"      # restore the exact pre-recycle tree
git commit -F /tmp/msg.txt            # one commit: the accumulated session work
git push origin arena/340fc2bc-hopefx-ai-trading
```

Three traps are worth naming. **The re-clone is shallow**, so `git merge --no-ff origin/main` fails with
`fatal: refusing to merge unrelated histories` until `git fetch --unshallow origin` restores the shared history — after
that the merge base (`801245bb84`) appears and the merge proceeds with the same single conflict. **Untracked files that
the incoming branches also add block the merge** (`data_layer/quotes.py`, `tests/unit/test_canonical_quotes.py`, …):
move them aside first, and if they are already in your backup tree they can be restored from it verbatim. And
**`git checkout --ours` on the useApi.ts conflict silently dropped one line main had added**
(`dataLayerApi.providerConfiguration`); the final `read-tree` commit restored it, which is the argument for restoring
from a verified tree rather than trusting a hand-resolved file.

The commit that carries it is **`894df5667`** — 31 files, +846/−185, whose tree is byte-identical to the verified
pre-recycle tree `94f063039579d04250b68ea6f1eed6ad146d69fe` (recorded in `/home/user/SESSION_BACKUP_TREE.txt`) — and it
is **pushed**: `636394ecb..894df5667`, remote tip == local HEAD. The tree includes the four merges (main, PR #386,
PR #385, and the owner's arc) plus every repair above, so the gate evidence in §0.21 and the earlier sweeps still
describes this content rather than a superseded one.

**Check-everything survey (owner directive, this turn).** Every remote branch was inspected: `main`, both open PRs
(#385 DRAFT on `codex/scale-concurrency-20261013`, #386 on `feature/kit-console-identity`), the owner's arc on this
branch, and the old session branch `arena/ba94b376` are all **ancestors of `894df5667`**. One branch is deliberately
not folded: **`gh-pages`** — an orphan `git merge-base`-less deployment branch of MkDocs output (50 commits, last
2026-03-29, `Deployed 4d3f878 with MkDocs version: 1.6.1`); it is generated site content, not source, and merging it
would import a parallel 2026 history that no code depends on. No open PR remains unfetched; nothing was force-pushed
and nothing discarded.

**Environment this pass left behind.** The recycle removed `.venv`, `frontend/node_modules` and all of `/tmp`, so the
rebuild is the §5 recipe from the top: `python3 -m venv .venv`, then the CI set with `hdwallet` removed (**the image
has no `Python.h` and no reachable apt archive**, so `quickfix`, `hdwallet`/`ed25519-blake2b` and anything else needing
a compiler cannot be installed; the repository's own tests skip the hdwallet ones for exactly this reason), then the
dev tools (`pytest*`, `fakeredis`, `ruff`, `bandit`, `pre-commit`, `mypy`). Redis and the API server are **not
running**; `.env`/`hopefx.db` may or may not have survived (`bootstrap_dev.py` regenerates them). The next pass should
finish the venv, re-run `pre-commit run --files $(git diff --name-only 504f567)` — the sweep over the complete
changed-file set — and then continue the standing order: **F-201** (owner decision, still open: the three options were
restated and none selected), **OPEN 2** (`BALANCE-SOURCE-SPLIT` P1 first, `DENSITY-CANNOT-REACH`), **PARTIAL 6**,
`F-35/F-36/F-37/F-40/F-41`, `F-79`, the OWNER set, then **Directive E items 3–6** (the largest unstarted work:
AI-hub intelligence grounded in the bops repo, the animated 3D background, narrative → computed display surfaces,
every page to operating-system grade), the channel gateway and the connected-data assistant.

---

### 0.23 2026-10-16 checkpoint (fourteenth) — everything is pushed, the gates are green over the whole changed set, and the live stack proves the safety chain

**State at entry.** Branch `arena/340fc2bc-hopefx-ai-trading`, HEAD `894df5667` (the rebuilt fold), gates red on
one file. The owner pushed again during the pass — the pause/merge/push cycle below is the standing procedure and it
worked twice in one session.

**What this pass did, in order.**

1. Repaired the last red and pushed `fe62e1dc5`: PR #386's `governed_action_panel.test.tsx` carries the same
   published identity digests the component does, and detect-secrets flags every one of them. Each now carries the
   repository's `pragma: allowlist secret` with its reason — **nothing deleted, no constant replaced, no hook
   skipped** — and the file's **18 tests still pass**.
2. Wrote `ca0771ac4`, §0.22: the fold, the recycle, and the recovery recipe that replaces the narrower §5b.
3. **Re-ran the complete changed-file sweep and it is GREEN: `pre-commit run --files $(git diff --name-only 504f567)`
   → RC=0, 29 hooks Passed** over all 82 files. Coverage rows from that run: `data_layer/quotes.py` 92 % ·
   `api/ws_live.py` 80 % · `ai/media/scene.py` 100 % · `data_feed/multi_source_feed.py` 84 % · `ai/jobs/runner.py`
   86 % · `ai/jobs/store.py` 82 % · `support/tickets.py` 99 % · `data/real_time_price_engine.py` 84 % ·
   `data_layer/types.py` 85 % · `brokers/paper_trading.py` 88 % · `data_layer/feeds/gold/yahoo.py` 100 %; recorded
   DEBT rows unchanged (`data_layer/orchestrator.py` 23 %, `api/safe_agent_platform.py` 76 %,
   `data_layer/feeds/gold/manager.py` 32 %); `ai/media/__init__.py` **N/A documentation-only** — the new verdict
   working as designed. Instruments after the merge: `docs_registry --check` **0 blocking / 1 baselined**,
   `doc_metrics --check` **13 / 40 / 0 drifted**, `gate_evidence --check` **47/47**, `correction_register --check`
   **105 / OPEN 2 / PARTIAL 6 / OWNER 5 / FIXED 92 · document agrees**.
4. The owner pushed **11 more commits** (a whole-application repair directive, the 50-product dashboard research and
   its registry rows). Fetched, merged clean (`9e30db099`), **pushed**: `3c5b3314b..9e30db099`, remote tip == local
   HEAD. Nothing was force-pushed and nothing was discarded in any of the three pushes this pass.
5. Rebuilt the environment the recycle destroyed (`.venv`, `frontend/node_modules`, all of `/tmp`) and brought the
   stack up, because the standard this programme is held to is a working product, not a green hook: bootstrap →
   redislite Redis (with the app's own `REDIS_PASSWORD`) → uvicorn :8000 → logins.
6. **Live evidence, including one unplanned safety-chain proof.** The dev paper account sat 11.00 % below its
   $100,000 peak, so `risk_manager` published `auto_halt:drawdown=11.00%>=10.0%` over Redis, the kill switch latched
   `ACTIVE`, `/api/health/ready` answered 503 with `failed_critical: ["kill_switch"]` and protected routes 503'd —
   then the sanctioned operator path `POST /api/admin/resume` (admin role + `HOPEFX_KILL_SWITCH_TOKEN`) returned
   `{"status":"resumed"}` and readiness returned to `ready: true, failed_critical: []`. No gate was weakened and no
   bypass used: this is the control working on state earlier seeded paper trades left behind, and it is the correct
   behaviour for a 10 % drawdown cap.
7. Authenticated reads answer truthfully rather than attractively: `positions []`; `orders {count: 0}`; `account
   balance 100000.0`; `journal []`; `performance {total_trades: 0, win_rate: null}`; `feed-status {state: "outage",
   is_live: false, sources_up: 0/6}`; `provider-configuration` unconfigured; `ml/health {status: "degraded", …}`
   with F-201's staleness fields surfacing; `regime {regime: "ranging"}`; `/api/evidence/panels` **64 panels**.
   Role boundaries hold live: `trader` → `/api/ai-core/jobs/kits` **403 `Role 'admin' required`**; `admin` → 200
   with the control-plane catalogue, `/verify` 200 `{"allowed": true, "runnable": false, "runnable_detail":
   "handler_release_absent; security_review_pending…"}` — a truthful refusal, not a promise — and `/catalog` 503
   with an actionable detail (`set AI_JOB_RUNNER_URL … Nothing was dispatched.`) instead of an invented catalogue.
8. Linked the owner's standing directive into the backlog — **A–H mapped to existing IDs with one authoritative
   status each, plus item I (whole-platform maintenance department) as genuinely uncovered scope** — in
   `IMPLEMENTATION-BACKLOG.md`, and registered the four documents the owner's arc added.

**Open, and truthfully listed.** **F-201** is unchanged and still the owner's: the shipped `advanced_oos.pkl` is
past the 30-day staleness gate, the engine refuses it, and the running stack shows exactly that
(`ml/health status degraded`). The directive explicitly does not authorise training, promotion, live trading or
deployment, so nothing was retrained or promoted. **Register OPEN 2** (`BALANCE-SOURCE-SPLIT` P1,
`DENSITY-CANNOT-REACH`), **PARTIAL 6**, **OWNER 5** (`MODEL-166-DAYS-OLD` is F-201), `F-35/F-36/F-37/F-40/F-41`,
`F-79`. **Directive E items 3–6 remain the largest unstarted work**, now merged with the directive's A–H and the
maintenance department: the bops reference repository is **not present in this sandbox** (recorded as a dependency,
per the directive's own rule), the animated head/background still needs the prototype review the owner requires
before a production UI change, the media workspace's 5/10/20-panel limits have not been measured, and the
listen→transcribe→respond→playback flow still needs a provider. `frontend/node_modules` exists again but the
**full vitest suite has still not been re-run** — do not quote a suite-wide frontend number until it has.

### 0.24 2026-10-16 checkpoint (fifteenth) — F-201 is settled by measurement, the AI job console's loop is closed, and the owner's Replay repair is applied and confirmed in a real browser

**State at entry.** Branch `arena/340fc2bc-hopefx-ai-trading`, local HEAD `f1ff33e0b` (the execution plane: a bounded
runner plus two reviewed handler releases), **not pushed**; remote tip `c93cd3c5d`. One file uncommitted
(`execution-kits/runner/hopefx_runner/__main__.py`, whose `--datasets-root` default pointed one directory too high).
The owner then pushed three commits of their own — a feature freeze that supersedes expansion, and a graded Replay
repair handoff — so the pause/merge/push cycle ran again and worked.

**The standing work order's "one completed vertical slice" is now demonstrated end to end, on the real stack.**
A single `report` job (`aac8ba07-8618-409d-a74b-ca90b79b88e2`) was requested through the real control plane, planned
and pinned by `ai/hub/kit_verifier.py`, delegated over HTTP with a real HMAC signature, executed by the bounded
runner as a child process, and its progress ledger returned stage by stage:

```
[verified ] kit report v0.1.0 verified (handler df76b9874d56…, security_review=reviewed)
[loaded   ] report v0.1.0, handler api 1, digest verified in child
[read     ] reading approved snapshot … (15197 rows)
[read     ] parsed 15197 bars, rejected 0
[measure  ] measuring platform section (pinned job identity)
[measure  ] measuring data section over 15197 bars
[compose  ] composing the report artifact
[succeeded ] job succeeded after 0.35s
```

The artifact at `var/runner-state/jobs/aac8ba07…/artifacts/report.json` was re-hashed outside the runner and matched
the digest the runner reported, and the record's own warnings carried the finding below. The one thing this pass
learned about the control plane the hard way: `POST /api/ai-core/jobs` returns **403** unless `requested_by` is the
signed-in operator's `user.id`, which the login response exposes as `user.id` and not as `sub` — that rule is
correct and was left alone.

**F-201 is closed by measurement, not by argument.** The owner authorised the retrain and conditioned it on the
result being professional. It was run on the clean bundled history (`data/XAUUSD_40Y.csv`, 6415 bars loaded, 8-year
held-out OOS, horizon 5, artifacts written to a rehearsal directory so the committed model could not be touched),
and **the platform's own gate refused the candidate**:

| gate input | measured | needed |
|---|---|---|
| `oos_accuracy` | **0.5708** | > always-up base rate, which on the same OOS window is **exactly 0.5708** |
| `oos_balanced_accuracy` | **0.5000** | > 0.5 |
| `oos_auc_ci_low` | **0.4966** (95 % block interval 0.4697–0.5221) | > 0.5 |

Both of `ml/oos_skill.skill_over_base_rate_check`'s conditions fail, so it returns *"a constant predictor does at
least as well"*: the model predicts UP on every bar. Nothing was promoted — `advanced_oos.pkl` is byte-identical
(`dc7454d8…`), no registry row was added, the staleness gate was never touched and no age limit was relaxed. The
run was then **repeated from the same HEAD and produced candidate sha256 `547619de…a5636` — the identical bytes**,
so the verdict is a property of the data and the gate rather than of one run. Two honest readings of the training
report worth carrying forward: the trainer's own log refuses the candidate independently (`OOS above chance (57.1%)
but below 68% production threshold`), and its `oos_significant: true` is the base-rate trap *inside the same file*
— the p-value is against 0.5 while the balanced accuracy against the real base rate is exactly 0.5. The engine
continues to refuse to serve a model, and that is now the **measured, recorded, correct** state rather than an
unexamined one. Evidence: `scripts/record_f201_retrain.py` (+ `--check`), `ml/saved_models/F201_RETRAIN_EVIDENCE_2026-10-16.json`,
`tests/unit/test_f201_retrain_was_measured_and_not_promoted.py` (6 tests, red before the evidence existed).

**F-207 is new, and the live slice is what found it.** The approved-snapshot registry's *default* resolves to
`data/XAUUSD_50Y.csv`: 15197 bars, 1968-01-01 → 2026-04-01, **308 OHLC coherence violations** (155 `high < max(open,
close)`, 153 `low > min(open, close)`), and **7821 flat bars (51.5 %)**, of which **2643 sit within 0.2 % of their
month's mean close** — the manufactured gap-fill signature `ml/train_advanced.py` warns about. The selection rule
("raw history before any derived reconstruction, then the greatest number of rows, then the latest last row") has no
notion of contamination, and the disagreement is internal: the trainer refuses this file by name while the job
surface hands it to every backtest that does not pin its own dataset. **Measured and surfaced, deliberately not
repaired** — the rule decides what every existing job reads, so it is its own change with its own blast radius.

**The console's loop is closed.** The vertical slice stopped one stage short: the console could *display* a job and
could not *verify* one, and its history was browser-local — it said so in its own copy ("no server-side list
endpoint exists, so this list is local"), so a job run from another session or before a reload was invisible in the
only surface that claims to show jobs. Now the runner answers `GET /v1/jobs` (newest-first **summaries**, bounded by
a `?limit=` cap and a scan cap, with `scan_truncated` reported rather than a partial answer presented as the whole
of it; an unreadable record is **listed**, because dropping it is how an operator concludes a job never ran) and
`GET /v1/jobs/{id}/artifacts/{name}` (the bytes, **re-measured before they are served** — a record that says "this
job produced these bytes" is describing something that no longer exists once they change, and serving them under
the recorded digest would present altered evidence as verified evidence). The control plane forwards both, forwards
`limit` rather than defaulting it, and maps `artifact_bytes_changed_since_measurement` to **409 and deliberately
not 502**, because a retry that turns altered evidence into a successful verify is the one outcome that route
exists to prevent. The console reads that history, expands a row into the named-stage ledger, and offers **Verify
bytes**, which fetches the bytes and hashes them in the browser with `crypto.subtle`; where that API is absent it
says it could not verify rather than reporting a match it never computed.

**The owner's Replay repair is applied, and now confirmed in a real browser.** All three defects were present in
current source before anything was applied: the empty-state action called `navigate('/ai-chart')` while a create
form existed, `createMut`/`stepMut`/`runMut`/`deleteMut` each reported to `console.error` and nowhere else, and the
session-list query destructured only `{ data, isLoading }` so a **failed** store rendered as `No replay sessions`
plus that same away-link. The graded patch applies cleanly and is now applied; the live pass is what the handoff said
was missing, and it now exists: signed in through the live sign-in form, navigated to `/replay`, clicked the new
**New replay session** control, and the route stayed `/replay` with the create form open in place and the breadcrumb
still reading `Dashboard › Analytics › Market Replay` — with the page's own footer stamp reading **`build 329fac914`**,
the pushed commit, so the bundle under test is the one carrying the repair. One correction to the handoff, found by
running it here: the patch's test used `{ exact: true }` on `getByRole`, which this tree's `@testing-library` types
reject as `TS2769`.

**Verified by this pass.** 8 runner-listing tests and 6 artifact-verification tests against a real socket, a real
runner and the real handler — including one that alters the file, asserts the refusal, restores it and asserts the
bytes are served again (a measurement, not a latch); 3 new control-plane route tests; one frontend test file whose
source-truth half runs with no backend and whose three live assertions ran against this deployment, hashing the
artifact's bytes here to the digest the runner reports; 18 Replay DOM tests (7 new + the pre-existing 11);
`npx tsc --noEmit` clean; eslint clean; `correction_register --check` **document agrees**.

**Not verified, stated plainly.** No suite-wide frontend run and no full-repository test run this pass — the numbers
above are the specific files exercised, not a project total. The Replay page's *failure* paths (list error + retry,
and the create/step/run/delete refusals) are proven in jsdom only; the live browser pass exercised the empty-state
path, which is the one that had the navigation defect. F-35 and F-37 remain open as aggregates — F-35 counted 58
away-links across ~35 pages and F-37 is a category; one page is not either of them.

**Commits.** `28356fece` (F-201 evidence) → `f1ff33e0b` (execution plane) → `a66b8b7ae` (console loop: history,
ledger, artifact verification) → `73d9f2557` (merge of the owner's feature freeze and Replay handoff) → `329fac914`
(the Replay repair, F-208) → and this checkpoint. Remote tip after the last push was `329fac914`.

**Next, under the owner's feature freeze — finish existing defects before adding anything.** The freeze's own
priority order is financial/security correctness → broken existing workflows → state/restart recovery → failing
checks, so the next unblocked step is the **F-35 queue on the pages that share Replay's shape** (a page whose
primary control navigates away, or whose mutation failures are invisible), driven by the instruments that already
exist rather than by a new survey. F-207's selection rule is the next financial-correctness item after that, and it
is held back only because changing what every unpinned job reads deserves its own checkpoint. Directive E items 3–6
and the A–H workstreams stay preserved in the backlog, unstarted, per the freeze.

---

### 0.25 2026-10-16 checkpoint (sixteenth) — the capability policy now applies to every agent, nine unchartable instruments are fixed, and the five references are one documented policy

Branch `arena/340fc2bc-hopefx-ai-trading`, from `227163a3f`. **Read
`docs/ai/REFERENCE_INTEGRATION_POLICY.md` first** — it is the single policy for the four external
references (OpenTerminal, NautilusTrader, REA, Bops): pins, licences, boundaries, the binding rules
R-1..R-14, the executable capability wiring, the freshness contract, troubleshooting and the deferred
queue. This checkpoint records what changed on top of it; the policy records what the rules are.

#### 1. The capability policy applies to every agent (owner directive §3) — FIXED

**Measured first, not assumed.** The agent surface was inventoried from the running table: **13
departments · 22 agents · 45 actions** (13 of them with no handler). `Department.agents` was read by
exactly two things — `as_dict()` and two tests. It was a label. There was **no agent-level authorization
anywhere**: any agent could call any tool its *operator* was permitted, and `enforce_agent_action` had
no caller under `ai/` or `core/` at all.

**Built as one decision with two axes, never a second authority.** `ToolPermissionRegistry` gained
`agent_grants=`/`department_grants=` as constructor arguments and one `review(…, agent=, department=)`
branch; `ai/departments/__init__.py` derives both from the same table
(`agent_capabilities()` → `department_capabilities()`), and `permission_registry()` passes them.
`ToolBus.invoke(agent=, department=)` threads the identity through both gates and into every audit
record. Consequences, all measured: `Execution Agent` → 6 `markets_execution.*` tools; `Compliance
Guard` → 4 `risk_compliance.*`; `Chat Assistant` → 6 `assistant.*`; unknown agent →
`agent_not_provisioned` **with an empty catalogue**; known-but-ungranted → `tool_not_granted_to_agent`;
empty name → `agent_not_named`; an agent declared in two departments → `ValueError` (union refused).
**58 of 58 registered tools are now held by at least one agent, with zero orphans.**

**Two defects were found by building it, and both are filed and repaired.**

* **F-210 (row 115) — the constitutional gate could not fail.** `ai/tools/bus.py` built the
  `enforce_agent_action` request as `"allowed_actions": set(allowed_actions or ())` — **the caller's own
  parameter** — while the server-derived `_Registered.allowed_actions` went along only as
  `allowed_tools`. `verify_agent_action_authorized(action, allowed_actions)` therefore compared the
  requested action against a set containing exactly that action. All four production call sites did it:
  `api/ai_core_actions.py` (the tool name came from the **HTTP request**), `ai/agent/loop.py` (the action
  came from the **model's plan**), and `ai/agent/runtime.py` twice. Every passing invocation in
  `tests/unit/test_ai_tool_bus.py` passed `allowed_actions={the tool it wanted}`, and the two tests that
  passed an empty set — including the one whose whole purpose was to prove the gate is reached — passed
  **vacuously**, proving the opposite of their own docstrings. Repaired by deriving the grant server-side
  (agent → department → the tool's own registration, and `{}` for an identity the registry does not know,
  so it fails closed) and updating all four call sites: the loop and runtime name their **department**
  (which is what an `Assignment` actually knows), and the read-only operator surface passes no grant at
  all. `allowed_actions` remains in the signature — callers pass it — but it is deliberately not
  authority, exactly as `approved=True` already is in the same registry. The three tests that encoded the
  defect were rewritten to attribute the call instead of supplying their own permission.
* **F-211 (row 116) — the derivation orphaned 13 tools.** `recall_memory` actions are built in
  `_MEMORY_ACTIONS` from the **keys** of `DEPARTMENTS` rather than declared in `department.actions`, so a
  grant derived from `actions` alone left all thirteen registered, permitted, advertised on the
  department surface, and reachable by **no agent**. Not an exploit before this pass (the axis did not
  exist), but the exact shape the axis exists to prevent. Repaired by unioning the department's memory
  action into its grant; `department_capabilities()` is computed **from** `agent_capabilities()` so the
  coarse identity is the union of the fine ones by construction.

**Evidence.** `tests/unit/test_every_agent_inherits_the_policy.py` **16 passed** (provisioning, future
agents via an injected department, least privilege, refusal attribution, the matrix, catalogue ↔
enforcement agreement); `tests/unit/test_ai_tool_bus.py` **15 passed**; the loop, runtime, orchestrator
and governed-action suites re-run green. The `place_order` behaviour is unchanged where it matters: the
Execution Agent that *holds* it is still refused `human_approval_required`, asserted in the new suite.

#### 2. Nine instruments the terminal offered were refused by the gate — FIXED

**F-212 (row 117), measured live.** After the owner's "every page offers every traded symbol" change
(`b3e9ed408`), `GET /api/trading/symbols` answers **17** instruments while
`api/auth.py::DEFAULT_ALLOWED_SYMBOLS` still held the original **eight** — and `.env.example` with it.
Served live: `XAGUSD, NZDUSD, USDCAD, US30, US500, NAS100, USOIL, UKOIL, XPTUSD` → **400** "not in the
permitted instrument list" from `/api/trading/ohlcv/{symbol}` *and* from order entry (same
`validate_order_symbol`), against the other eight → **503** "No real OHLCV data available", which is the
honest outage. This is the ETHUSD divergence the allowlist test's own docstring describes, nine times
over.

Repaired structurally rather than by editing the number: the instrument table moved to
`api/symbol_catalogue.py` — a module neither side owns, importing nothing — `api/trading.py` imports it
as `_SYMBOL_CATALOGUE` so its three readers are untouched, and the allowlist default is now
`",".join(SYMBOL_CATALOGUE)`. `.env.example` carries the seventeen. The env var still narrows the set;
it can no longer disagree with the platform. Verified: the moved table is byte-identical to the old one
(parsed-dict comparison), and the test-level red proof is exact — with the source of truth re-pointed
and the old default in place, `test_instrument_allowlist_agrees.py` failed on **exactly those 9**
symbols and passed the other 13 parameters; after the repair, **22 passed**. New
`tests/unit/test_symbol_catalogue.py` (**9 passed**) pins both directions, the identity of the imported
table, the absence of a re-typed literal, and frontend/server agreement.

**F-213 (row 118) — why nobody saw it.** `pytest tests/unit` did not fail one test; it **aborted
collection**: `test_instrument_allowlist_agrees.py` parsed `const SYMBOLS = […]` from `Trading.tsx`, the
owner's commit deleted that array, and because the parse happens inside a `parametrize` decorator the
`assert` fired **at import**. One error, zero results from the whole directory. That is how a
nine-symbol user-facing divergence sat behind a green-looking targeted run. Repaired by reading the
shared catalogue and asserting the page still consumes the hook — and the full suite is now run with
`--continue-on-collection-errors` so no single stale file can hide the rest again.

#### 3. The four references are one documented policy (owner §2, §4, §4A, §7)

* **`docs/ai/REFERENCE_INTEGRATION_POLICY.md`** — the single entry point: the four pins with licences
  and boundaries, evidence vocabulary (advertised / source-confirmed / test-proven / runtime-proven /
  not established), binding rules **R-1..R-14** (typed tools only and no arbitrary URLs; a freshness
  envelope for every observation; a declared maximum usable age; an outage that is visible; `GLD` is not
  `XAUUSD`; code permission ≠ data entitlement; no shared-secret tenancy; no replacement of the ledger,
  broker or gateway; isolated non-authoritative simulation workers; approved artifacts only; external
  text as untrusted data; no competing orchestration stack), the executable wiring chain with file:line
  references, the capability-matrix fields (including the ones named **unstated** rather than guessed),
  the freshness contract, a troubleshooting table and the verification map.
* **`docs/ai/OPENTERMINAL_REFERENCE_REVIEW_2026-10-16.md`** — the pinned review plus the source-linked
  **crosswalk**. Verified in source: 15 widget types; 1,000/1,000 cache bounds with **no age limit, no
  stale flag, no background revalidation** (stale-on-error, not stale-while-revalidate); honest
  `GLD`/`UUP` proxy labels; `routes/ai.ts` a single Anthropic POST with **no `tools`**; shared-secret
  route auth with a localhost default; SQLite `REAL` manual portfolio. Crosswalk outcome: **no
  component adopted**; charts, watchlist, news, calendar, sentiment and research are already **existing**
  in HOPEFX, macro tooling and provider health are **partial**, screener/heatmap/options/insider are
  **missing** (measured: no `/api/**` route matches them), and the workspace, cache behaviour, AI stack,
  portfolio tracker, shared-secret auth and Next/Express stack are **incompatible by design** so they
  cannot be absorbed by accident.
* **`docs/ai/NAUTILUS_TRADER_REFERENCE_REVIEW_2026-10-16.md`** — pinned at
  `5b88254a689a3f87bb538a576d4c03f1277ca78c`; verified in source: `2.0.0rc8`, `>=3.13,<3.15`,
  **LGPL-3.0-only**, `engine.rs`/`result.rs` present, `MIGRATION_V2.md` (v1/v2 share an import name,
  different APIs), 19 adapters including `sandbox` (**no OANDA and no MT5 anywhere in the source**, and
  none in the integration docs), and its own README line 152 putting dashboards, distributed
  orchestration and AI/ML out of scope. **The measured blocker: this environment has Python 3.11.2
  only** (`/usr/bin/python3.11`), so v2 cannot be installed here and v1 is not a substitute — recorded
  as REF-01's blocker, not as a reason to change HOPEFX's interpreter. LGPL is not MIT: the notice,
  source-availability and relinking questions are recorded for the distribution model, and no code has
  been linked.
* **Discoverability, because markdown alone proves nothing.** `AGENTS.md`, `CLAUDE.md`, this handover
  and the standing directive all point at the one policy; `tests/unit/test_the_reference_policy_is_wired.py`
  (**16 passed** after the wiring; the fifth pin added a parametrised case) asserts that, asserts each pin appears in the policy, asserts the
  registry carries both identity axes, asserts **no registered action is held by no agent** (F-211's
  guard), asserts the bus no longer builds the constitutional request from the caller's parameter
  (F-210's guard, as source truth), asserts no production caller passes `allowed_actions={…}`, and
  asserts the deferred items exist in the canonical backlog rather than as TODOs.
* **Deferred, in the canonical tracker** (`audit-2026-10/IMPLEMENTATION-BACKLOG.md` §
  *reference-integration queue*): REF-01 NautilusTrader simulation worker (blocked, with its acceptance
  checks and next action), REF-02 market-research tool with a freshness envelope, REF-03 durable
  per-feed provider health, REF-04 screener/heatmap/options/insider (needs entitlement), REF-05
  Bops-informed takeover protocol (reimplement, FSL forbids copying), **REF-06 ManimGX render worker**
  (blocked: published wheels are `cp313-abi3`/`>=3.13` and this box runs 3.11.2; and no open acceptance
  item needs animation). None is authorized work.

#### 4. Checks actually run in this pass (commands and outcomes, not claims)

| Command | Outcome |
|---|---|
| `.venv/bin/python -m pytest tests/unit/test_every_agent_inherits_the_policy.py -q` | **16 passed** |
| `.venv/bin/python -m pytest tests/unit/test_ai_tool_bus.py -q` | **15 passed** |
| `.venv/bin/python -m pytest tests/unit/test_orchestration_does_not_starve_or_reorder.py -q` | **35 passed** (its fake bus demanded the old caller-supplied grant; corrected to the real contract and to assert the department) |
| `.venv/bin/python -m pytest tests/unit/test_instrument_allowlist_agrees.py -q` | **9 failed / 13 passed** before the repair (red proof), **22 passed** after |
| `.venv/bin/python -m pytest tests/unit/test_symbol_catalogue.py -q` | **9 passed** |
| `.venv/bin/python -m pytest tests/unit/test_the_reference_policy_is_wired.py -q` | **15 passed** |
| `.venv/bin/ruff check` on every touched file | clean |
| live `GET /api/trading/ohlcv/{symbol}` for all 17 | 8 → 503 (honest outage), 9 → 400 before the repair (evidence on row 117) |
| catalogue move integrity | parsed-dict comparison before/after: **identical**, 17 instruments |

Not run, and not claimed: a live server restart to see the corrected allowlist answer on the running
stack (the change is in the tree, the process still holds the old value) — that is the first item below.
A full `tests/unit` run was started and then **stopped deliberately**: the tree changed under it, so its
result would have described a tree that no longer existed. The per-module coverage gate runs in the table
below are what replaced it, and a clean full-suite run on a frozen tree is the second item below.

#### 4b. The coverage gate was failing five modules on the pushed tip — FIXED (F-214, row 119)

Committing the work above failed the repository's per-module coverage gate, and the honest reading of that
was not "try again": measured in a **worktree of `227163a3f`** so the tree under test was not the tree being
changed, the gate could not produce a number for `ai/tools/bus.py` (TIMED OUT, 13 paired files),
`core/ai_tool_permissions.py` (TIMED OUT, 20 files) or `ai/agent/loop.py` (TIMED OUT, 6 files), and measured
`api/ai_core_actions.py` at 79.51 % and `ai/agent/runtime.py` at 77.21 % against the 80 % floor. **All five
were red on the pushed tip**, before any change in this checkpoint.

Two measured mechanisms, not guesses. The import scan over-collects — `ai/tools/bus.py` resolves to 14 test
files because most of the AI suite mentions it — and the timeout formula `max(60, min(180, 10 × files))` is
too small for a *focused* set whose tests are inherently slow: `ai/agent/loop.py`'s two-file set needs **96 s**
because it is testing deadlines and cut-offs. The uncovered lines were not filler either:
`api/ai_core_actions.py` had never executed its whole `/explanation` route (including the 400/429/503
refusals), its review-task listing, or the governance record written when a human rejects a proposal.

**Three repairs, none of which moves the threshold and none of which skips a module.** The pairings are
narrowed by `_EXPLICIT_PAIRINGS` to the files whose assertions are *about* each module; the per-module budget
becomes a 120 s floor with a bounded 30 s-per-file extension to a 300 s ceiling (the total hook budget is
unchanged); the uncovered behaviour gets real tests — `tests/unit/test_ai_core_governed_action_paths.py`
(**12 passed**) and `tests/unit/test_runtime_refusals_and_deadlines.py` (**27 passed**) — and the department
axis and approval branches this pass added to `core/ai_tool_permissions.py` were themselves uncovered, now
tested in `test_every_agent_inherits_the_policy.py` (**26 passed**).

Measured after the repair, with the gate's own command: `ai/tools/bus.py` **87 %**,
`core/ai_tool_permissions.py` **82 %**, `ai/agent/loop.py` **97 %**, `api/ai_core_actions.py` **100 %**,
`ai/agent/runtime.py` **92 %**, `ai/departments/__init__.py` **83 %** — six OK.

**One regression the repair exposed, reported because it was mine:** with the loop no longer passing
`allowed_actions`, `tests/unit/test_agentic_converse_loop.py` failed 4 of 11 (HEAD: 11 passed) against a fake
bus that demanded the caller's own permission — the same pattern as the orchestrator double. The production
path was verified correct (`run_loop(department="assistant")` → `permission_granted`, and the assistant's
seven tools are granted to that department); the double was asserting the defect. Corrected: 11 passed. A
sweep of every other test touching the bus and the permission registry — 12 files, **222 passed** — found no
further fallout.

#### 4c. The fifth reference — ManimGX (assessment only, deferred)

The owner's newest message adds **ManimGX** to the reference set. Assessed the way the others were:
pinned, read at that commit, and recorded with the boundary and the limits of the review —
`docs/ai/MANIMGX_REFERENCE_REVIEW_2026-10-16.md`, plus R-15..R-18 in the one policy.

* **Pin and artifact, both verified outside the review's prose.** Commit
  `cfd33af5aa7cc0d6aa7dfe13919744e2124629dc` (2026-10-15, GitHub reports the signature *unverified*), and
  the published artifact: PyPI `manimgx` **0.1.1**, seven files — `cp313-abi3` wheels for macOS 11+
  (arm64/x86_64), manylinux_2_28 (aarch64/x86_64), Windows amd64, `pyemscripten_2026_0_wasm32`, and an
  sdist — every one declaring `Requires-Python >=3.13`.
* **The blocker is the same measured one as REF-01**: this environment has Python 3.11.2 only, and an
  `abi3` wheel tagged `cp313` is not importable from it. Separate environment or nothing; HOPEFX's
  interpreter is not touched.
* **A licence discrepancy worth recording rather than smoothing over.** The project's own README says
  its native wheels "include x264 and are GPL-3.0-or-later as a whole"; the pinned `pyproject.toml`
  carries a long aggregated `AND` expression naming many terms. Those are not the same statement, the
  browser bundle is a different artifact again, and nothing here is a licence opinion — the review says
  exactly that, and R-18 requires the exact artifact's notices to be recorded before any distribution.
* **What was not done, stated plainly**: no install, no render, no benchmark, no device test, and the
  official documentation site (`manimgx.academa.ai`, including its `llms.txt`) is outside this sandbox's
  egress allowlist — so the review rests on the pinned repository, its READMEs and package metadata.
* **Rules the reference adds anyway**: a scene *is* Python execution, so it runs from reviewed templates
  with validated data under the existing sandbox and job controls (R-15); rendered numbers must be read
  from a recorded, already-verified trace and playback must mutate nothing (R-16); the documented
  default voice calls a paid external service, so voice stays behind existing provider controls and
  silent rendering must work without it (R-17); and artifact/licence notices are recorded before
  shipping (R-18).
* **Deferred, not started**: `REF-06` in the canonical backlog, with its measured blockers, acceptance
  checks and next action. No open acceptance item needs animation to be correct — F-207's OHLC
  violations and the replay/accounting comparison are data-truth repairs, and a picture of a wrong
  number is still wrong.

#### 4d. The nine refused instruments, re-probed on the running process

The three commits are pushed (`657256ed6` verified on the remote with `git ls-remote`), the API was
restarted on that commit (`uvicorn app:app`, `0.0.0.0:8000`, `/api/health` → `{"ready": true}`), and the
allowlist repair was re-probed through real authentication — `POST /api/auth/login` as the bootstrap
superadmin account, credential read from `.env` and never recorded in any file or report. Evidence:
`/home/user/live-evidence/allowlist-live-2026-10-16.txt`.

* **All nine previously-refused instruments now answer `503 ohlcv_unavailable`** ("No real OHLCV data
  available for …") instead of `400 "Symbol '…' is not in the permitted instrument list."` — XAGUSD,
  NZDUSD, USDCAD, US30, US500, NAS100, USOIL, UKOIL, XPTUSD.
* The three that were always permitted (XAUUSD, EURUSD, BTCUSD) answer the same `503`: this environment
  has no market-data feed configured, so *accepted but unfeedable* is the correct answer for all twelve,
  and it is a different answer from *refused*.
* **Unauthenticated is still `401`** — the change derived the allowlist; it did not loosen authentication.
* `GET /api/trading/symbols` → **200, 17 instruments**, and none of the nine is missing from the
  advertised list: the interface and the allowlist now agree in both directions.
* **What this does not prove, stated so it is not read into the result:** that data exists for those
  nine instruments. 503 is the honest "no feed" answer, not a fill. Confirming an actual candle for a
  newly permitted instrument needs a configured provider and is separate work.

#### 5. Next unblocked work

1. ~~Push and verify the remote~~ **DONE**: `227163a3f → 657256ed6` on
   `arena/340fc2bc-hopefx-ai-trading`, confirmed with `git ls-remote` (remote tip equals local HEAD).
   ~~Restart the API and confirm the nine symbols answer 503~~ **DONE and recorded live** — see
   § 4d below.
2. **Finish the full `tests/unit` sweep on this tree** (`--continue-on-collection-errors`) and report its
   actual result. The earlier attempt was stopped deliberately when the tree changed under it; its log
   describes a tree that no longer exists and must not be cited.
3. **Frontend and end-to-end proof** for the touched surfaces: `tsc`/`eslint`, then §6's
   request → execution → display → verification chain on the running stack.
4. Directive E items 3–6 remain the largest unstarted block; F-35 and F-207 remain OPEN as recorded.

1. **Restart the API and confirm the nine symbols now answer 503 (no data) instead of 400** — the
   allowlist repair is verified at test level and in-process, not yet on the running process.
2. Finish the full `tests/unit` sweep on this tree and report its actual result.
3. `docs/REGISTRY.toml` entries for the three new documents, and the registered-doc checks.
4. Directive E items 3–6 remain the largest unstarted block; F-35 and F-207 remain OPEN as recorded.

### 0.27 2026-10-16 checkpoint (eighteenth) — the fourth finding on the register is closed by repairing the rule, not by relaxing the tests

#### 1. F-207 is fixed — the default snapshot is no longer the contaminated one

Row 112 measured a real internal contradiction: `approved-snapshots.json::default_snapshot_ref` resolved to
`data/XAUUSD_50Y.csv` while `ml/train_advanced.py` refuses that same file by name, so every AI-core job that
did not pin a dataset ran over contaminated bars. The repair is in the **rule**, not in the symptom:

* `scripts/build_approved_snapshots.py` decides the default with a contamination-first rule
  (`DEFAULT_RULE`, `SUSPICIOUS_FLAT_BAR_SHARE = 0.20`), measuring each candidate into a `quality` block that
  is now carried per snapshot in the registry itself — so the registry states *why* a file is default;
* `default_preference()` / `rank_snapshots()` are functions, and `default_reason` names the files that were
  demoted; the earlier draft was an inline comparison, which is why the RED run reported
  `AttributeError: default_preference` — that is the expected shape of "the rule was not yet a thing";
* the new default is `approved_local_snapshot_2026_10_16_3376bc_xauusd-5y` (`data/XAUUSD_5Y.csv`): **0 OHLC
  coherence violations, 0 flat bars, 1256 rows**, against the demoted `…6d5bfb_xauusd-50y` (**290 violating
  rows, 7821 flat bars = 51.5 %**, 15197 rows);
* **nothing was deleted (Directive C)**: every contaminated snapshot stays registered, listed and pinnable,
  and `ai/hub/kit_verifier.py` now carries `verdict` / `ohlc_violations` / `flat_bars` in the payload so a
  caller that pins one can see what it chose.

#### 2. The repair did not weaken the two tests that depended on the old default — and that is the point

Two existing tests proved "the contamination check runs" by requiring the **default** to be malformed
(`coherence.coherent is False`; `warning_count > 0`). Re-contaminating the default or loosening the assertions
were both refused. Instead the runner's own boundary was respected: a caller *can* pin a dataset
(`RunnerJobRequest.dataset_ref` is resolved against the registry), and the runner **refuses a dataset it does
not hold** (`dataset_absent` — found by reading the refusal body, not by guessing). So:

| Test | Before | After |
|---|---|---|
| `test_a_report_job_completes_with_a_measured_artifact` | asserted the default reports `coherent is False` | asserts the unpinned default reports **`coherent is True`** *and* that pinning the contaminated history makes the same code path report **`coherent is False` with a warning** — i.e. the check can still fail |
| `test_a_summary_stays_a_summary` | asserted `warning_count > 0` from the default | pins the contaminated snapshot (chosen from the registry's `quality` block, not hardcoded) so the count has something to count; equality with the record is untouched |
| both fixtures | staged only the default snapshot | stage **every registered snapshot** — a runner box holds the approved set it was provisioned with, which is what makes an explicit pin resolvable |

#### 3. Evidence actually run for this checkpoint

| Check | Command | Result |
|---|---|---|
| F-207's own test | `pytest tests/unit/test_the_default_snapshot_is_not_the_contaminated_one.py` | RED **5 failed** (pre-repair) → GREEN **9 passed** |
| The two repaired tests | `pytest tests/unit/test_bounded_runner_completes_a_job_end_to_end.py tests/unit/test_runner_lists_what_it_has_run.py` | **14 passed, 0 failed** |
| The runner/kit/default surface | `pytest` over the 7 files that reference the registry or the verifier | **131 passed, 0 failed** |
| Behavioural proof of the rule change | rank both rules directly | old rule → `…xauusd-50y`; new rule → `…xauusd-5y` |
| Register / docs / REMAINING | `correction_register.py --check`, `docs_registry.py --check`, `docs_freshness.py --check`, `build_remaining.py --check` | **document agrees** (105 · OPEN 2 · PARTIAL 6 · OWNER 5 · FIXED 92); docs **0 blocking, 1 baselined**; freshness **0 / 0**; REMAINING matches |

**Not claimed:** these are the files under test, not a re-run of the historical suite; the full `tests/unit`
sweep on the frozen tree was still running at this checkpoint and is reported in §0.28, not assumed here.
**Still open:** F-35 (recorded in its own row), and the `compose`/runner deployment note.

#### 4. The precise next action for the successor

1. Read the full `tests/unit` sweep result for the frozen tree (reported separately, from the log — never assumed).
2. Continue the standing directive's workstreams from `docs/audit/ARENA_STANDING_IMPLEMENTATION_DIRECTIVE_2026-10-16.md`,
   taking the next unstarted workstream with the same rule as here: measure first, repair the rule, and prove the
   control can still refuse.

### 0.28 2026-10-16 checkpoint (nineteenth) — the dashboard's figures stop sending the reader away, and the measurement says how much is left

#### 1. What was measured, and how

`audit-2026-10/browser/drilldown.mjs` — the operating-page test the audit wrote and had only ever run over 7
routes — was run over the full 96-route list on the running stack, signing in through the app's own form and
clicking each page's controls one at a time, recording per click whether the result appeared **on that page**
or the browser left it. 28 routes completed before the run was stopped deliberately (the frontend was about to
be rebuilt, and a census taken across a rebuild is not a census). Their result, archived as
`audit-2026-10/drilldown/drilldown-baseline-2026-10-16.json`:

| measure | value |
|---|---|
| routes measured | 28 |
| controls clicked | 151 |
| clicks that **left the page** | **59** (39 %) |
| clicks that stayed | 92, of which **32 produced no visible change at all** |
| worst page | `/dashboard` (+ `/home`, which redirects to it): 8 clicks, **7 away** |
| committed as | `audit-2026-10/drilldown/drilldown-baseline-2026-10-16.tsv` (per route); the raw trace JSON stays on disk — one captured browser error carries a chromium frame id the secret scanner flags, and editing evidence to satisfy a scanner is worse than publishing counts |
| next | `/nuclear` 5/8 away · `/geopolitical` 4/8 · `/trade`, `/trading`, `/bot`, `/ai-chart-dashboard` 3 each |

The dashboard's seven were all the same defect in one shape: headline figures rendered as `<a href>`. Clicking
"EQUITY $100,000" to ask what moved it went to `/wallet`; clicking the Sharpe tile went to `/performance`. The
reader's question ("what is this number") was answered by losing the page they were reading — the owner's own
complaint, one component over.

#### 2. The repair: an answer in place, and the door kept

Both dashboard surfaces — the six command-strip figures and the five standing tiles — are now **disclosures**
that open a named `role="region"` panel under the row:

* the rows come from `frontend/src/components/figureAnswerRows.ts`, pure functions over data the page has
  already loaded, following three rules the tests assert: an unmeasured reading renders **`—`** (the live
  screenshot shows "Account drawdown —", never `0.00`); a total built from part of the book says how many rows
  it covers (`1 of 2 marked`); a figure with nothing to explain says so in words rather than showing a blank
  panel;
* the route the tile used to be is **kept**: a real `a[href]` in the tile's corner carrying the same accessible
  name and href it always had (F187), at the WCAG 2.2 minimum target size of 24×24 — the 44px target is the
  in-place answer. Nothing became unreachable, and the F187 assertions were **strengthened** to assert both
  affordances rather than relaxed to accept one;
* one panel opens at a time, and the same control closes it.

#### 3. Before and after, scored by one rule

`browser/score-drilldown.py` reads a census artifact and separates a click that left the page **through a
control that declared its destination** (the figures' kept `figure-door-link`, whose accessible name says
"… — open the balance and every movement in it") from one that left **without saying so** — which is F-35.
It also names the third and fourth states the test has always seen: stayed-and-answered, and stayed-and-
nothing-changed ("dead"). Both runs are scored by the same rule, and the raw counts are printed beside it so
a reader who rejects the distinction can still read the column the audit always published.

| | baseline (28 routes, 151 clicks) | repaired build (first 10 routes, 51 clicks) |
|---|---|---|
| away, undeclared | **59 (39.1 %)** | **12 (23.5 %)** |
| away, declared (the kept doors) | 0 | 6 |
| stayed and answered | 60 (39.7 %) | 26 (51.0 %) |
| stayed and nothing changed | 32 (21.2 %) | 7 (13.7 %) |
| `/dashboard` + `/home` each | undeclared 7 · declared 0 · in place 1 | **undeclared 1 · declared 3 · in place 4** |

#### 4. Proof on the running build

`audit-2026-10/browser/figure-answers-in-place-proof.mjs` signs in through the app's own form, clicks each of
the six figures, and records the URL, the expanded state, the panel's own lines and its door link:

| figure | stayed on `/dashboard` | named region | door link | closed by the same control |
|---|---|---|---|---|
| Equity · Daily P&L · Max DD · Open Trades · Net exposure · Unrealised | **6 / 6** | **6 / 6** | **6 / 6** (`/wallet`, `/journal`, `/performance`, `/trade`, `/portfolio`, `/portfolio`) | **6 / 6** |

Evidence: `live-evidence/figure-answers-in-place-2026-10-16.json` and `figure-answer-Equity.png`. The panel's
first version photographed the page *after* closing the panel — a screenshot that proves nothing about a
panel's contents; the probe was corrected to photograph it open, and the screenshot above is the corrected one.

#### 5. Tests, gates, and what is not claimed

| check | result |
|---|---|
| `frontend/src/test/a_figure_answers_where_it_is_asked.test.tsx` (new) | **7 passed** — no navigation, named region, door survives as `a[href]`, one-at-a-time, `—` not zero, partial-total coverage, empty book |
| `frontend/src/test/dashboard_heading_outline.test.tsx` (F187, strengthened) | **8 passed** |
| every test file touching Dashboard / CommandStrip / the model (38 files) | **852 passed, 10 skipped, 0 failed** |
| `tsc --noEmit`, `eslint` over the changed files | clean |
| colour ratchet | 425 literals across 74 files — **unchanged** (the new styles use tokens only) |
| docs gates · REMAINING · register | 0 blocking / 1 baselined · matches (85 lines) · 105 findings, document agrees |

**Not claimed:** that the remaining routes are fine — 59 away-clicks were measured and the rest of the 96-route
pass is in flight, its result to be reported from its own log. **Not claimed:** that the empty account makes an
interesting panel; the figures are `—`/`+$0.00` because this deployment has no closed trades, and the panel
says exactly that.

#### 6. The precise next action for the successor

1. Read the 96-route pass (`drilldown-full-2026-10-16.json`) when it exits and take the next cluster by weight —
   `/nuclear`, `/geopolitical`, then the pages with 3.
2. Continue the standing directive's workstreams; F-35 stays **open** until the away-clicks stop being measurable
   on the pages that still have them.

### 0.29 2026-10-16 checkpoint (twentieth) — a sixth reference arrives with a page standard attached, and neither is copied

#### 1. What the owner added, in the owner's terms

> *"Most pages in the user interface are write-up. I want them to be operational workspaces. Some parts might
> be 3-D or any other annotation. I want us to have less write-up in pages — operational working-space pages,
> elite standard — and I don't want five pages packed up inside one page."*
>
> *"Don't copy the hub — see how it works and how it can improve HOPEFX."*

APEX-UI is named as the **AI Hub's visual composition**. Two things were deliberately not done: the reference
was not vendored or copied, and the page standard was not left in a chat message.

#### 2. Where the instruction now lives (one maintained copy)

| Document | Holds |
|---|---|
| `docs/audit/APEX_UI_AI_HUB_COMPOSITION_DIRECTIVE_2026-10-16.md` | The instruction, the layered composition standard in HOPEFX tokens, the typed session/run state contract (`disconnected · ready · listening · processing · tool_execution · awaiting_approval · speaking · interrupted · cancelled · failed`), the three rendering tiers each of which keeps every control, the prototype-first order of work, the acceptance plan, and the explicit **"what is not built"** table |
| `docs/ai/APEX_UI_REFERENCE_REVIEW_2026-10-16.md` | The evidence: pin/licence/attribution verified through the repository API, the component and dependency inventory at the pin, the React-19 compatibility finding, and a **first-hand** reading of the shader and graph mechanisms — each with *what HOPEFX takes* and *what must not travel* |
| `docs/ai/REFERENCE_INTEGRATION_POLICY.md` (the one policy) | Now **six** references, with `REF-07` and the binding rules **R-19..R-23**: decoration never carries data; live state is derived, never simulated; port by re-implementation with attribution honoured; the operational-workspace standard applies to every page; prototype before replacing a production surface |
| `AGENTS.md`, `CLAUDE.md`, the standing directive (§4C) | Point at the two documents above. The standing directive's reference section now says six, and §4C recasts workstream G/F-35 as *this* standard: "left the page without saying so" and "stayed and did nothing at all" are both defects |

#### 3. What was verified about the reference, and what was not

Verified through the GitHub API at `a8732fad1078a809cadfa810cb0d89cf4445dbed`: the commit exists (2026-09-11,
author `RubenM1990`), its message states the humanoid is not in the repository, its signature is **unverified**,
the repository is **MIT** and not archived, and `package.json` declares Next 15.3.8 / React ^19 / three ^0.184 /
`@react-three/fiber` ^9.6.1 / `@react-three/postprocessing` ^3.0.4. `CREDITS.md` names two MIT community
components and carries **placeholder** upstream URLs.

**Measured here, not assumed:** HOPEFX's own frontend is already on React `19.2.6`, so the reference's
React-19 R3F generation is the compatible one — the obstacle is not React but that HOPEFX installs no 3D
library at all, and that the community files' provenance is unresolved upstream. That is why R-21 requires
re-implementation and why nothing was copied.

**Read first-hand for this checkpoint** (file/line recorded in the review): `ShaderBackground.jsx` is one
full-screen quad driven by four uniforms (`iResolution`, `iFlow`, `iVoiceIntensity`, `iGold`) with the colour
passed as a Boolean prop; `ReasoningWeb.jsx` builds its constellation from an **18-row table hardcoded in the
component**, and the published page passes no trace — so its edges are composition, not communication.

**Not verified, and not claimed:** no local build, no GPU or frame-time measurement, no device test, and no
implementation. The owner's cloud-browser observations are quoted as the owner's, and WebGL context creation
failed there, so the shader and particle core are source-confirmed but **not** runtime-verified.

#### 4. Tests and gates for this checkpoint

`tests/unit/test_the_reference_policy_is_wired.py` now asserts six pinned references, the composition
directive's existence and its three claims (operational surfaces, one page one job, the measured criterion),
and that the directive is reachable from `AGENTS.md`, `CLAUDE.md` and the standing directive — **21 passed**.
Docs registry: **0 blocking, 1 baselined**; freshness **0 / 0**; the two new documents carry owners and
subjects in `docs/REGISTRY.toml`; `REF-07` is recorded in the backlog as *authorized, not built*.

#### 5. The precise next action for the successor

Continue workstream G/F-35 as the same standard: take the next route the census names (`/nuclear` — five
undeclared departures and two dead timeframe controls; `/geopolitical` — four and two), make the controls act
where they are or say where they go, and re-measure. The composition prototype waits on R-23 and the owner's
prototype review; the page repairs do not wait on anything.

---

### 0.30 2026-10-16 checkpoint (twenty-first) — `/nuclear` told the truth about a socket and a lie about its data, and both halves are now measured

The census named `/nuclear` as a cluster (five undeclared departures, two dead timeframe controls). Working
it found a larger defect than the cluster, and the sequence matters because the first instrument was wrong:
`page.on('websocket')` reported **no socket at all**, which would have meant the page was fabricated. It is
not. Re-measured by patching `window.WebSocket` through `page.evaluateOnNewDocument` *before* the app's own
scripts, the page opens `ws://127.0.0.1:8000/ws/nuclear` and it opens cleanly. The instrument, not the page,
had been lying.

#### 1. What the page was actually doing

The endpoint sends this every two seconds:

```json
{"type": "nuclear_chart_update", "data": {"severity": 0, "nuclear_level": 0, "action": "normal",
 "trading_paused": false, "explanation": "rule-based system triggered NORMAL …", "event_count": 0}}
```

The hook read it as `const m = msg as NuclearChartState; if (m.nuclear != null) setChartState(m)`. `data` was
never unwrapped, so `m.nuclear` was always `undefined`, so **every** snapshot was discarded — by an `if` with
no `else`, no counter and no log. The transport label came from `status === 'connected' ? 'LIVE'`, which is a
statement about the socket, so the page could be honest about the connection and mute about the emptiness:
`NUCLEAR WS: LIVE` over a chart that had received nothing since it opened. The endpoint is also not what the
client's type says it is — `nuclear_chart_update` carries supervisor status, never `ts`, `price` or `bars`.

#### 2. What was built

* `frontend/src/features/chart-bot/lib/nuclearProtocol.ts` — reads a frame for **what it carries**: unwraps
  `data`, classifies `chart_state` / `status_snapshot` / `alert` / `control` / `malformed`, and names the
  fields a message did not bring. Lifecycle frames keep their own meaning (`nuclear_alert` carries a
  `severity`, and letting content decide would read an alert as a chart update); `nuclear_chart_update` does
  not, because that is the one type measured lying about its shape.
* The hook routes by that classification — status snapshots reach the store through a new `setStatusSnapshot`
  path, and a frame it cannot read is counted with its reason (`noteMessage`) rather than swallowed. The store
  gained `feedReceived / feedApplied / feedDropped / feedLastDiagnosis / feedConnectedSince`.
* `transportLabel` refuses `LIVE` until data has arrived (`WS UP · NO DATA` while connected and empty), and one
  `feedLine` states the situation: *"Connected for 4s, and the feed has sent 4 status snapshots (severity,
  level, action) but no price or candles. The chart stays empty rather than drawing another source's
  figures."* The desktop bar and the mobile view both read from it.
* `/api/nuclear/snapshot` — which served this deployment's quote, nuclear level and decision trace to an
  unauthenticated caller while its doc row called it "aggregate sentiment score, no user data" — now declares
  `require_role("trader")` like its sibling, and the pin that allowed it open was deleted rather than reworded.

#### 3. Evidence, and what it does not claim

* `audit-2026-10/browser/nuclear-timeframe-proof.mjs` — **8/8 checks** against the running build, including
  the two that matter: the page no longer says `LIVE` when nothing has arrived, and no disabled timeframe
  announces itself as pressed. That second check **failed on the first run against my own repair**
  (`aria-pressed={isActive}` on a disabled button) and is why the component now uses
  `isActive && !unavailable`. Evidence: `/home/user/live-evidence/nuclear-timeframe-proof.json`.
* `frontend/src/test/the_nuclear_feed_is_read_not_assumed.test.ts` **15 passed**;
  `a_timeframe_button_may_not_lie_about_its_data.test.ts` **9 passed**; `npx tsc --noEmit` rc=0 (3m02 on a
  loaded box); eslint rc=0; `npm run build` rc=0 (113 precache entries).
* Backend: `tests/unit/test_the_nuclear_snapshot_requires_a_token.py` **4 passed**;
  `tests/unit/test_api_endpoint_doc_is_generated.py` **9 passed** after regenerating `docs/API_ENDPOINTS.md`
  (`--check` clean). The regeneration also corrected three routes the committed doc had drifted from.
* **Not claimed:** the chart still has no candles. The engine is alive (`GET /api/nuclear/snapshot` answers)
  but its `bars` are empty and its price is `"source": "cached"` — there is no market-data source configured
  on this deployment, the same condition F-215 records for `/ai-chart`. That is F-218, recorded as PARTIAL:
  the page can no longer imply a chart it does not have, and the endpoint still streams a status payload under
  the chart's message name. Renaming a wire message deserves its own regression and its own proof.
* The census in flight (`operating-page-click-sweep-96-ro-f3369066`, 46/96 at this checkpoint) is a
  **mixed-build** artifact — the frontend was rebuilt twice while it ran — so its later routes must not be
  scored as one build. The cluster repairs it found (`/geopolitical`, `/trade`, `/orders`, `/positions/:id`)
  are the next work, and each gets its own targeted proof rather than a census pass.

#### 4. The precise next action for the successor

Continue workstream G/F-35 with `/geopolitical` — four undeclared departures and a `↗ worldmonitor.app` door
that leaves the platform — using the same method: measure the route with the control-level probe, repair the
control where it is or make it say where it goes, then prove it in the browser with a targeted run. The
`/nuclear` cluster itself is closed: both defects are repaired, both are proven, and F-218/F-215 remain open
questions about market-data availability rather than about this page.


### 0.31 2026-10-16 checkpoint (twenty-second) — the reference is the floor: a card that said LIVE proves nothing, and the policy now says what "ahead" means

The owner's instruction was explicit: do not copy the platform, study how it works and be **ahead** of it.
Two things came out of taking that literally.

**1. The policy now states the standard for adopting a mechanism (R-24).** A mechanism is adopted only when
HOPEFX's version is better on a stated axis, and the comparison is written into
`docs/ai/REFERENCE_INTEGRATION_POLICY.md`: a Boolean gold prop versus a token layer every surface reads;
an `online`-style state passed in versus `transportLabel()` refusing `LIVE` until data has arrived; an 18-row
hardcoded constellation versus edges only from verified delegation events; a demo completion cycle versus no
demo behaviour in production; a published page with no test versus a failing-first regression and a browser
proof; source limitations repaired while adapting rather than after. The consequence for the queue is stated
plainly: the operating-page repairs are the work this unblocks, and a repair that merely *looks* like the
reference has not met the standard.

**2. The next cluster was measured and one of its two readings was wrong.** `/geopolitical` was recorded as
four undeclared departures and one dead control. Measuring it directly: the dead control is the group
selector's **default tab** (`Crisis Zones`) — clicking it changing nothing is correct behaviour, which is what
the census classifier is for and why its output is a reading rather than a gate. The real defect sat in the
same card: `WORLD MONITOR  ● LIVE`, literal text, in every state, over a payload that carries only URLs the
backend builds — no fetch time, no freshness, no confirmation that worldmonitor.app answers — while the page
in the same file already rendered "backend could not reach worldmonitor.app". It now derives from the frame's
own load event with an 8 s stall timer, the base style no longer pulses permanently, the group selector and
layer toggles announce their state, and every external door says "(opens in a new tab)" to a screen reader.

Evidence, all measured against the running build: `audit-2026-10/browser/world-monitor-card-proof.mjs`
**4/4** (`/home/user/live-evidence/geopolitical-world-monitor-proof.json`), the card's test **4 passed**,
`npx tsc --noEmit` rc=0, eslint rc=0, `npm run build` rc=0. Committed and pushed with the `/nuclear` repair;
remote HEAD verified equal to local.

**3. The screenshot found what the probe could not.** The proof run checked the bar; the page's own header
still carried `● LIVE` — the same defect, one element higher. The grep it triggered found five more literal
liveness badges across the app: three are the same defect (`NewsTicker.tsx:69`, `PnLDashboard.tsx:325`,
`SuperAdminDashboard.tsx:502`) and are recorded as **F-222 / row 127** with their exact locations, because each
needs its own data source identified before its label can mean anything; two are already derived
(`Trading.tsx:226`, `AIChartBot.tsx:135`) and one reads a prop (`Sidebar.tsx:133`). The nuclear header now
derives from `transportLabel`, so the header and the bar cannot disagree — proved by re-running the
screenshot: `WS UP · NO DATA` above a bar saying the same.

**Next:** the census's remaining clusters (`/trade` 3, `/orders` 3 no-visible-result, `/positions/:id` 2), each
measured with the control-level probe and proved with its own targeted browser run; then F-222's three
locations, one page at a time, each with its source identified and its own browser proof. F-218 and F-215 (no
market-data source on this deployment) stay open as *availability* questions, not page defects.

### 0.32 2026-10-16 checkpoint (twenty-third) — a money figure stops claiming to be live, and says where its number came from

**1. The claim had no read behind it.** `/pnl` printed a literal `● LIVE $183,220.00` beside the equity
headline. The figure comes from `GET /api/pnl/summary` polled every 30s, and react-query **keeps the last good
payload when a poll fails** — so the badge asserted liveness over an arbitrarily old reading: an outage with no
outage label, on money. The label is now derived (`frontend/src/lib/pnlFreshness.ts`, pure and unit-tested):
`down` (a failed attempt) outranks `live` (a read inside two poll intervals) and `stale` (older than that), and
the badge states the age of its own read in every state. The interval is one constant
(`SUMMARY_POLL_MS = 30_000`), shared by the query and the freshness bound, so the two cannot drift apart.

**2. The proof found a defect in my own copy.** The first run of `browser/pnl-equity-badge-proof.mjs` came back
4/4 and printed the live title: `Equity read from /api/pnl/summary **just now ago**`. The phrase had been
concatenated from the age instead of chosen by it; the module now picks `agePhrase` once (there is a test named
after it), and the proof rejects that wording so it cannot come back through the browser path.

**3. Looking at the page, not the element, found two more.** The same screenshot showed `Open Positions 0`
carrying its own literal sub-label **`Live`** — the same class as F-222, one tile over — and `Avg Slippage
0.00 bps / Per fill` and `Avg Latency 0.0 ms / Order → fill` printed as measurements while the summary reported
`total_fills = 0`. Both are recorded (**F-223 / row 128**) and both are repaired: the position count is settled
by `ReadingProvenance` (the age of the read that produced it, `last known — the latest read failed` when the
read fails), and a per-fill average requires at least one fill to average over. The live payload is the
evidence: `total_fills=0` with `—` and `No fills yet` under both averages.

**Proven, with the deployment running:** `pnl-equity-badge-proof.mjs` **6/6** — the badge states `● LIVE $0.00 ·
just now` with its provenance in the title, then `NO FEED · last $0.00 · 30s ago` once the browser aborts
`/api/pnl/summary` (3 aborted reads), keeping the last value that succeeded; the tile moves `updated just now`
→ `last known — the latest read failed`; the per-fill tiles withhold their averages. Static: the badge test
family **17 passed**, `cd frontend && npx tsc --noEmit` **rc=0** (0 lines), `npx eslint` on the module and the
page **rc=0**, `npm run build` **rc=0**. The guard has teeth: the pre-repair revision of `PnLDashboard.tsx`
contains the literal `● LIVE`, has no `EquityReadingBadge` and passes no `dataUpdatedAt`.

**4. The rule, stated once.** A liveness label must come from something that happened, and a figure that was
never measured must not be printed as `0.00` — `—` plus the reason. Both are now guarded in one test family per
page, and the two remaining `● LIVE` sites are named with their file:line in F-222 rather than patched blind.

**Next:** F-222's two remaining locations (`NewsTicker.tsx:69`, `SuperAdminDashboard.tsx:502`), each with its
source identified first and its own browser proof, and the same question asked of every other page that prints
`0.00` for a value it never measured.

### 0.33 2026-10-16 checkpoint (twenty-fourth) — the AI hub stops asserting its authority and starts deriving it, and the whole-tree sweep is triaged

**0. The sandbox recycled mid-turn; nothing was lost.** Local `.git` came back at the branch point while the
recent files and my uncommitted work stayed on disk, and `.venv`/`node_modules` were gone. The three pushes of
this session were already on the remote (`9f4859f3b` = tip), so the recovery was `git fetch` → `git reset
--soft FETCH_HEAD` → `git reset` (index refresh; the working tree was never touched), which left exactly two
modified files — the two repairs described in §0.33.3 — and no lost work. `.env` was regenerated with
`scripts/bootstrap_dev.py`, `.venv` rebuilt from `requirements-ci.txt` minus `hdwallet` (no build toolchain on
this box), `frontend/node_modules` restored with `npm ci`, and the audit probe directory with `npm install`
(it has no lockfile by design).

**1. The owner's newest instruction, obeyed as a check rather than as a direction to imitate:** *don't copy the
AI interface — see how it works, improve HOPEFX, be ahead of the platform.* The reference's constellation is
`ReasoningWeb.jsx`: an 18-row table hardcoded in the component, fixed x/y, no trace ever passed to it — so the
question "which parts of *our* AI surface are drawn from constants?" was worth asking, and the answer included
a page on our side. **`/ai-core` drew five fixed stages** (`Perception → World model → Planner → Executor →
Memory`) from a literal array, each with a hand-written sub-label, next to a hand-written boundary line. That is
now **F-224 / row 129**: replaced by **Task activity**, derived end to end.

**2. What "ahead" means here, concretely** (the seventh row of R-24's comparison table):

| the platform sent to us | HOPEFX's version | axis |
|---|---|---|
| 18 rows hardcoded in the component; the published page passes it no trace | nodes are the server's `GET /api/ai-core/tools` payload — class, risk, approval flag, reason string verbatim; positions are a pure function of that payload | evidence |
| edges are composition (x/y suggest relations) | an edge exists **only** for a run record the runner returned; no record, no line | evidence |
| a published page with no test | `the_ai_hub_shows_only_authority_it_can_derive.test.tsx` (12 passed) + `browser/task-activity-scene-proof.mjs` (**5/5** against the live build) | verification |
| WebGL shader, no fallback path | plain SVG: no GPU, no context loss, correct on iPad/Safari as-is | robustness |
| motion by default | `prefers-reduced-motion` honoured; polling suspends when the scene is offscreen; observers and timers torn down | robustness |
| a demo that animates completion | a record that cannot be read says so, with the server's own sentence and remedy | truthfulness |

**3. Measured on the running deployment** (`task-activity-scene-proof.mjs`, 5/5; the proof compares every claim
on screen against the payload the page itself received): `Registry read just now · read-only boundary · not live
mode`; **`6 callable here · 0 offered but not runnable · 52 withheld from this surface`**; the withheld list
grouped by the server's reasons (47 read-only, 2 live-trading, 2 paper-trading, 1 irreversible); and the run
record as `Activity record unavailable — the AI job runner has no endpoint: set AI_JOB_RUNNER_URL … Nothing was
dispatched.` The map drew 58 nodes for 6 + 52 tools, and A4 confirms none of the old stage names survive in the
section. Static: `npx tsc --noEmit` **rc=0**, `npx eslint` on the three files **rc=0**, `npm run build` **rc=0**.

**4. The whole-tree unit sweep finished** (pid 15853, on the frozen revision `de59fdd32`): **88 failed, 29 317
passed, 95 skipped, 1 xfailed, 16 errors in 4270 s**. Triage, so the number is not left as a scare: 29 of the
failure sections are `503` at test setup (they need the live server and were run against a stopped API), 18 are
`403` on endpoints whose revocation store was down, 2 are Redis/revocation, leaving ~9 assertion failures and a
handful of type/key errors. Re-running the 12 files that produced most of those failures **at today's HEAD**
gave `39 failed, 164 passed, 16 errors`, and the other **20 files carrying sweep failures gave `9 failed, 356
passed, 1 skipped`** — so the sweep's shape is mostly environmental, and the real residue at HEAD is nine
assertions, of which **two are repaired in this commit**:
`test_the_page_catalogue_matches_the_navigation_source` (the assistant's page catalogue was stale against
`navConfig.ts`; regenerated with `python scripts/ai_platform_catalogue.py --write` — 45 lines, 68 pages) and
`test_every_script_the_documentation_tells_an_operator_to_run_exists` (a plan document told operators to run
`scripts/adr_checker.py`, which does not exist; the script is `scripts/adr.py`, whose `--check` returns 0 with
22 well-formed records). Verified: **22 passed** across both files.

**5. Named and left open, precisely** — seven assertion failures at HEAD, none of them touched by this commit,
each listed so the next pass starts from names instead of a number: `test_audit_fixes.py` (impersonate token
accepted by `decode_access_token`), `test_kill_switch_redis_latch.py` (listener outer-exception logging),
`test_refresh_rotation_is_idempotent.py` (a stale body token with a valid cookie must heal, not end the session;
`assert 503 == 200`), `test_the_state_store_follows_the_event_loop.py`, `test_coverage_gate_injections.py` (the
pinned four-module table), and the two analyzer gates below.

**6. The analyzer gates are honest but not yet satisfied**, and they name their own items:
`tests/unit/test_code_analyzer_suppression_is_uniform.py::test_the_repo_is_still_clean` and
`test_drift_guard_has_a_writer.py::test_the_repo_still_has_no_high_severity_findings` report a critical
`hardcoded_secret` at `audit-2026-10/redis_protocol_standin.py:52` (the `REDIS_PASSWORD=` example inside the
module docstring), five high `nan_leak` at `backtesting/symbol_history.py:353-363` (the log-price loop),
high `broken_router` at `core/review_surfaces.py:1`, and two medium `swallowed_exception`. These are findings to
repair or to suppress *through the documented marker vocabulary* — never by weakening the gate — and they are
the first item of the next turn.

**Next:** the two remaining F-222 locations (`NewsTicker.tsx:69`, `SuperAdminDashboard.tsx:502`) with their
sources identified first; the seven sweep failures above; the analyzer items in §0.33.6 through the documented
suppression path; and the same "drawn from a constant?" question applied to the *other* AI surfaces, where the
Defensive-intelligence strip is the next candidate rather than an assumed pass.

### 0.34 2026-10-17 checkpoint (twenty-fifth) — the sweep's twelve remaining failures are closed, and the two that were tests were tests that had fallen behind stronger behaviour

**1. The whole-tree sweep's shape, re-measured with the stack up.** The sweep (frozen revision `de59fdd32`)
reported 88 failed / 16 errors; §0.33 triaged that to nine assertions at HEAD. Re-running the same twelve files
at HEAD **with the API and Redis running** turned 39 failed + 16 errors into 12 failed / 207 passed — so 27 of
those 39 and every setup error were environmental (503 at setup with the API stopped; 403s from an unavailable
revocation store). The twelve that remained were real, and they are now **closed: 220 passed, 0 failed** on the
identical command.

| failure | cause found | repair |
|---|---|---|
| six `TestLeaderboardKey` tests | the leaderboard deliberately stopped ranking synthetic profiles and now ranks **measured closed trades** (a trader with no closed trades is not listed, and `0.00` is never invented); the tests still injected `sharpe_ratio`/`total_pnl` fields | rewritten against the rule that runs: seeded closed trades, ranks sequential, sort = measured mean P&L (tie-broken by trade count), `sharpe is None` below two trades, and a new test that **no snapshot is written when nobody has a measured trade** |
| five `test_deployment_identity` tests | `.github/workflows/deploy.yml` was rewritten (`DEPLOY_SHA` → `DEPLOY_COMMIT`, manual dispatch now requires the evidence tuple `verified_commit`/`verified_run_id`/`verified_artifact_id`/`verified_artifact_digest`) and the manifests now carry an explicit `${HOPEFX_RELEASE_DIGEST}` that `release.yml` renders and then proves gone (`! grep -R`); the tests still named the old identifiers and expected a literal tag | updated to the invariants the files now hold: one commit variable carried from the completed run, the evidence tuple required, and every app image digest-bound (literal `sha256:<64 hex>` or the release placeholder) with no `:latest`, no `main`, no bare tag |
| `test_write_route_reachability_is_measured` | committed artifact said 526 routes, live said 527 | regenerated by its own tool: **527 write routes, 369 called from the frontend (was 355), 142 unreferenced (was 155), 706 frontend files scanned (was 615)** — a real improvement in reachability, not just a count |

The two test groups were repaired as tests because the behaviour they guard had moved **forward**: a performance
table that refuses to invent a row, and a deployment that must name the evidence it came from. Neither gate was
weakened — the leaderboard tests gained a control for the anti-invention rule, and the deployment tests gained a
mutable-selector check. One fixture defect surfaced only in the batch (six setup errors, `module 'api' has no
attribute 'trading'`): the fixture patched `api.trading` by dotted string, which imports the package first; it now
patches the module object, and the 12-file batch is green.

**2. The sandbox recycled again** (second time this session) — local `.git` back at the branch point, `.venv`
gone, remote intact at `49df7ff2d`. Recovery was the same `fetch → reset --soft → reset`, which left exactly the
two intentionally-untracked census files. Note for the next session: a fresh `.venv` means `pre-commit` is not
installed and `.git/hooks` is empty, so a commit can succeed **without any hook running**; the `aebfa394b` commit
was made that way and then proved with `pre-commit run --files` over its exact eight changed files (12 checks
passed, including bandit, detect-secrets and the per-module coverage gate). Always check for the hook.

**3. Green, with exact scope.** 12-file subset **220 passed** (was 39 failed + 16 errors); leaderboard+auth+replay
+deployment+artifact **102 passed**; both analyzer suites and every self-healer/drift suite **32 passed**; the
scan is **0 findings** with **no suppression markers**; deployment+image-provenance **19 passed**; write-route
suite **10 passed**. `npx tsc --noEmit` rc=0, `npm run build` rc=0 (from §0.33). Colour ratchet 425/425, emoji 0,
page-shell 73/74, symbol-source OK (all `--check`, rc=0).

**Next:** F-222's two remaining `● LIVE` sites (`NewsTicker.tsx:69`, `SuperAdminDashboard.tsx:502`) with their
sources identified first; the same "drawn from a constant?" question for the Defensive-intelligence strip; then a
fresh whole-tree sweep on a single build (the 4 270 s frozen-revision run must not be quoted as current).

### 0.35 2026-10-17 checkpoint (twenty-sixth) — the last two `● LIVE` labels are derived, and the page around one of them showed the next cluster

**1. F-222 is closed, all four sites.** The two that remained needed *different sources*, which is why they were
not patched blind:
`NewsTicker` is fed by `news_item` frames on the platform socket, so `lib/feedClaims.newsTickerState()` takes the
socket state and the newest headline's time: `● LIVE` only inside a ten-minute window, `○ QUIET · 41m` when the
socket is up and the news is old, `○ FEED DOWN` when it is not (the headlines stay — they are the last ones
received — but the claim changes), and `● CONNECTED` with the sentence "no freshness claim is made" when a
headline carries no usable time. `SuperAdminDashboard`'s pulsing green pill sat beside a badge in the same row
that already said `last confirmed …` or `never reached`; `engineModeClaim()` now shows the engine's own reported
mode, `UNCONFIRMED` after a failed read, `PAPER · STALE` when the last read is older than 90 s — and the
`animate-pulse` is gone, because motion asserting activity is the same defect wearing an animation.

**2. Proved on the running deployment** (`browser/live-labels-proof.mjs`, **3/3**): the header pill read `PAPER`
while `/superadmin/engine/status` answered `200` with `mode: "paper"`, its title said *read 1s ago*, and its dot
did not pulse. The news strip was recorded as **absent** on this deployment — the store holds no news items, so
the component renders nothing — and the proof says so rather than counting an absent element as a pass. Unit
family `a_live_label_must_come_from_a_source.test.tsx` **10 passed** (socket states, the quiet boundary, the
no-usable-time case, the failed-read case, the stale case, and a DOM render of both derived labels);
`npx tsc --noEmit` clean, `eslint` rc=0, `npm run build` rc=0.

**3. Looking at the whole page found the next cluster (F-225 / row 130).** The same screenshot shows
`Avg Response 0ms`, `Error Rate 0.0%`, `DB Connections 0` and `Redis Memory 0 MB` printed as measurements while
the header says `ENGINE STOPPED`. `CPU Usage 57.9%` and `Memory 29.1%` *are* genuine host readings, which is the
point: the panels mix measured and unmeasured figures in one grid, so a reader has no way to tell which zero is
a fact. It is the `/pnl` defect (F-223) one page over, and it is recorded with the four values named rather than
folded into this checkpoint. It is not repaired here because the four do not share a source — request timing, a
counter window, the DB pool and the Redis client each answer separately, and "is `0` a measurement or an
absence?" has to be decided per figure.

**Next:** F-225's four figures, one source at a time (the rule F-223 set: `—` plus the reason when nothing was
measured); then the Defensive-intelligence strip's own "drawn from a constant?" check; then a fresh whole-tree
sweep on a single build, since the 4 270 s run still quoted in §0.33 is a frozen-revision artifact.

### 0.36 2026-10-17 checkpoint (twenty-seventh) — a figure with no source is now an em dash and a reason, and the page that showed it was lying in four more places

F-225 is closed. `/superadmin`'s Overview could not express "not measured": the payload defaulted every figure to a
number and overwrote only what the host could read, so `Avg Response 0ms`, `Error Rate 0.0%`, `DB Connections 0` and
`Redis Memory 0 MB` reached the screen as measurements, `Uptime` was the literal `99.9`, and `system_health` — which
started at `"healthy"` and was only ever downgraded — returned a clean bill of health assembled from zeros.

The repair gives the payload the vocabulary it lacked. Both `/overview` and the infrastructure endpoints now carry a
`measured`/`unmeasured` split: a figure no source answered for is `null` and named in `unmeasured` with a reason, a figure
a source did answer for keeps its value **including a genuine zero**, and `system_health` gained `unknown`, awarded
whenever error-rate, CPU or memory went unmeasured. On this deployment the live payload now says `unknown`→`degraded`
(with a real 100 % CPU reading), and names `uptime_pct` ("the 99.9 % this surface used to show was a constant"),
`db_connections` ("pg_stat_activity is unavailable on sqlite"), `redis_memory_mb`, `error_rate_pct` and `avg_response_ms`.

Four more instances of the same defect were found behind the panel, each by looking at what the screen printed rather
than at the handler I had just fixed:

- `/infra/db` ran three PostgreSQL-only probes behind bare `except: pass` — and **could never reach its success branch at
  all**, because `pool.size` is an int attribute on this SQLAlchemy and calling it raised; every request took the error
  fallback, which is where the zeros were really coming from.
- `/infra/cache` computed six figures from `{}` after suppressing a failed `INFO` — a connected cache with no memory.
- `/infra/queues` fabricated an entire `default` queue, with `workers` set to the host's CPU count, whenever Redis was
  unreachable.
- The panel declared `max_connections`, `query_time_avg_ms` and `deadlocks`, three fields **no endpoint returns**, and
  printed `0/0` and `0.0ms` for them.

All four are fixed in the same terms: `null` plus the reason, the invented fields deleted rather than zero-filled, queue
depths only from a cache that answered, `workers: null` because worker registration is not a cache fact.

**One gate changed, deliberately, and it changed narrower.** The invariant check was red on
`/api/performance/equity-curve` — `31/31 list items are identical` — for returning 31 identical balances at 31
genuinely distinct timestamps, which is exactly what an idle paper account produces. Its duplicate signature excluded
time-like keys, so any time series collapsed into "tiling". The signature now excludes identifier-like keys only and
keeps time, which means a record must repeat **at the same instant** to count as duplicated. Verified against four
payloads: tiled rectangles, 31 rows at one repeated instant, and 8 tiled model rows with distinct indices all still
ERROR; the idle equity series is clean. Recorded as F-226 so the change has a reason on file.

**Proof.** Tests: 11 passed in the new family (including an all-sources-down case that must yield `null` + reasons +
`unknown`, and a source scan that forbids `data.x ?? 0` from creeping back), 255 passed across the five affected files.
Browser proof `audit-2026-10/browser/superadmin-no-phantom-zeros-proof.mjs` **4/4**, whose assertions are made against
the payload the page itself received: every unmeasured figure shows its reason, none is rendered as a number, the
measured CPU/memory readings survive, and the badge is never better than its evidence. The screenshot
(`live-evidence/superadmin-unmeasured-figures.png`) shows `—` with a reason in all five places. Gate:
`scripts/runtime_invariant_check.py` **rc=0, 0 errors**, 589 routes smoke-tested.

**Next:** the Defensive-intelligence strip's own "drawn from a constant?" check — the same question F-225 asked of
`uptime_pct`, asked of that strip's figures; then a fresh whole-tree sweep on a single build.

### 0.37 2026-10-17 checkpoint (twenty-eighth) — the defensive strip stops quoting a constant, and unknown stops wearing red

F-227. The Defensive-intelligence strip on `/ai-core` printed `External execution: **Refused**` — a string literal in the
component, in the success colour, whether or not `agent.external_execution` in the payload it had just received said so.
The same strip printed `0 / 0 registry checks resolved` whenever the capability registry could not be read, because the
endpoint fell back to `coverage.get(field, 0)`: a question nobody managed to ask, rendered as a measured zero.

The repair keeps the strip's claims on the payload. The execution label is now `executionLabel(data.agent.
external_execution)` — `refused`/`permitted`/`gated` map to words, anything unrecognised prints verbatim, so a policy
change cannot arrive disguised as `Refused`. Every capability count is `null` when the registry raised, with a reason per
field in `unmeasured`, and both readers of the payload (`DefensiveIntelligencePanel`, `EvidenceExplanationPanel`) render
`—`. A third, smaller correction: `tone()` had been sending `unmeasured` down the same branch as a failure, so every
detector the registry had not reached was painted the same red as one that had genuinely failed its gate — unknown now
has its own neutral tone.

**Proven failing-first.** The three divergence tests (a `gated` payload must not print `Refused`; an unrecognised value
must print verbatim; a null registry must render `— / —`) were run against the unrepaired component and failed 3/3; the
tone test likewise failed against the old `tone()`. Both were then restored and pass. This matters here because on this
deployment the live payload happens to say `refused`, so a passing browser proof alone could not tell a hardcoded label
from a derived one — the divergence is covered at unit level.

**Proof.** Backend 5 passed (including `test_a_registry_that_did_not_answer_is_not_a_registry_of_zero`), frontend 5
passed, 28 passed across the four AI-panel test files, 16 across the two backend files touched in this and the previous
checkpoint. Browser proof `audit-2026-10/browser/ai-core-defensive-derivation-proof.mjs` **3/3** on the live stack, whose
assertions compare the rendered strip with the JSON the page itself received: payload `external_execution=refused` → strip
`Refused`; payload `verified/checked = 240/240` → strip `240 / 240`. Live payload: 240 capabilities, 240 verified, 14
readiness measured, 226 reachability unknown, status `degraded`.

**The theme difference between the two screenshots is resolved, and it was not a defect.** `/ai-core` rendered dark in one
proof while `/superadmin` rendered light in another. Both pages were then probed with `prefers-color-scheme` pinned each
way: dark → both `data-theme="dark"`, background `rgb(14, 16, 19)`; light → both `data-theme="light"`, background
`rgb(244, 242, 238)`. `index.html` stamps the attribute before the bundle evaluates, from `localStorage['hopefx-theme']`
or the OS preference, so the two proof launches had simply reported different media settings. The theme is global and
every page follows it.

**Next:** a fresh whole-tree sweep on a single build — the 4 270 s run still quoted in §0.33 is a frozen-revision
artifact — then reconcile the sweep against rows 119–132 before opening anything new.

### 0.38 2026-10-17 checkpoint (twenty-ninth) — the drill-down goes five levels on one page, and the registry becomes a place you can walk

The owner's correction was direct: *"a click the drill down is worst than anything i ever see it dosent drill down to the
depth that i want … each pages have turn to operating pages not redirect and very small write."* That is F-35's number
written in a sentence — 39.1 % of clicks left the page, 21.2 % stayed and did nothing — and the cause was structural: a
row was a label, not a record. Nothing in the front end could descend more than one level, so there was no depth to reach.

**What now exists.** `hub/spatial/drill.ts` is the contract: unbounded depth by construction (a test walks ten levels),
paths that round-trip through a URL key, a `gapsIn()` collector that gathers every unmeasured field once at the level it
appears, and a rule that a record is either navigable or carries the reason it is not — so a leaf is never an empty box.
`DrilldownInspector` renders it: level list on the left, breadcrumb and field table on the right, monospace values, tabular
rows, 11–12 px type, an `unmeasured` strip instead of scattered em dashes, and destructive actions in their own slot
behind a confirm. `SpatialScene` draws the same records in space — **on the repo's own orthographic projector**
(`surface3d.ts`), not a new engine — with leader-line annotations that avoid each other, a ground grid for depth, orbit,
wheel zoom, arrow-key walking, offscreen suspension and reduced-motion handling.

**The first surface rebuilt on it is the capability registry**, which was previously prose plus a table: a new `Registry`
tab on `/ai-core` composes `RegistryWorkspace` over the real payloads. It renders **5 levels and 235 records** —
registry → department → agent → capability → verdict — where height is the share of each department's actions that are
wired, radius is agents + actions, and a dashed ring marks a record the registry declares but has not verified. The
position is mirrored into `?record=` so a five-level place can be linked, and the URL is the seed on load.

`/api/ai-core/capabilities/matrix` is new and read-only. `ai.departments.agent_capability_matrix()` has existed since the
capability policy landed and was reachable from tests only; a policy nobody can open cannot be inspected. The route
returns the registry's rows **unchanged** and the test asserts exactly that, so the page cannot drift from the table the
tool bus enforces.

**Two defects found while proving it, both real:**

1. The tree is built twice — the directory arrives, then the capability matrix. Storing the drill position as node
   objects restored the *pre-matrix* nodes, so an agent showed "no deeper records" while the matrix returned six
   capabilities for it. The position is now stored as a key and resolved against the current tree.
2. Resolving by id was still not enough — a path of matching ids can point at nodes of a different shape. The inspector
   now seeds from the **resolved** nodes, so a rebuilt tree always supplies its own children.

**Proof, and what each check ties to.** `audit-2026-10/browser/registry-workspace-proof.mjs` **5/5**: the canvas carries
ink *and* its accessible description names the payload's node count; the inspector opens at L1/5; **four clicks reach
L5/5 while the URL stays on `/ai-core`**; the floor states why it is the floor; and the stat strip's counts equal the
payload's (13 departments, 77 matrix rows). Tests: 13 frontend (traversal, seed replacement across a rebuilt tree, em
dash rather than zero, five-level adapter, unreachable registry as absent counts) and 6 backend.

**What this does not claim.** This is one surface. `F-41` (depth floors across 96 pages), `F-37` (capability as prose),
`F-35` (away-clicks) and `WP-07` remain open as a page programme, and the measured baseline in the APEX directive is
unchanged until the drilldown census is re-run. The next pages take the same two modules in the same order: payload →
adapter → scene → tree → proof.

**Next:** apply this to the trading surfaces the owner named first (Trade, Orders, Portfolio), then re-run the click census
so the away-click percentage is measured again rather than quoted.

### 0.39 2026-10-17 checkpoint (thirtieth) — the open book gets the same treatment, and the endpoint stops calling three things "empty"

The second surface on the drill engine is `/portfolio`: a **spatial record view of the open book** above the positions
table. The table stays for scanning; the workspace is for inspecting, and the two read the same payload.

Depth is four levels — **book → position → price levels → protective orders** — and the floor is the answer a trader
actually wants: *"No stop and no target are attached to this position. That is a real exposure, not a missing field —
nothing would close it automatically."* Height is the unrealised P&L as a share of the book's largest swing, radius is the
notional, a node without a broker mark is drawn dashed, and **no edges are drawn at all**, because positions have no
verified relation to one another and a link invented to fill space would be a relationship the platform never asserted.

The endpoint behind it had to be repaired first (F-229). `GET /api/portfolio/positions` returned
`{"positions": [], "total": 0}` for three different situations — the account could not be isolated, the broker exposed no
position read, and the account genuinely held nothing — and it coerced broker figures with
`float(getattr(p, "current_price", 0.0))`, so an unreported mark became a `0.00` price that then divided a P&L and a
weight into numbers nobody measured. Now the two failures come back empty **with a reason** and `total: null`, a real
empty book stays `[]`/`0`, and the figures are `None` when the broker did not report them.

**Proof, stated exactly.** Backend 4 passed (unreadable ≠ empty, a broker with no read named as such, a missing mark
absent, and a real `0.0` surviving as a control), frontend 6 passed, 62 passed across the portfolio unit files. The
browser proof `positions-workspace-proof.mjs` is **2/2** and it is honest about what it saw: **this stack holds no open
positions**, so the page drew the stated empty state (`"No open positions."`) rather than a canvas, and the proof asserts
exactly that instead of pretending to click. The populated drill is proven at unit level. That distinction is written
here so nobody later reads the browser proof as evidence of the four-level click path.

**An earlier version of that proof lied**, briefly: its failure text said "canvas present" when the canvas was absent. The
detail line now reports what it measured (`canvas present: false`), and the check no longer demands a canvas where the
component deliberately draws none.

**Next:** the populated-book browser proof needs seeded paper positions (the paper broker can place them; this stack has
no price feed yet), then Orders and Trade take the same two modules, and the drilldown census is re-run so the away-click
percentage is measured again rather than quoted.

### 0.40 2026-10-17 checkpoint (thirty-first) — the order book, and the ticket that shows its own record

**`/orders`** now opens with the book as records, above the blotter that stays for scanning. Depth is
five levels under an order — **order → decision → gate → the request that run was hashed over** — and
a refusal hangs from the book at the four levels it actually has, because a refusal has no order above
it and padding the tree to match would be a lie about the shape of the record.

That surface needed two reads and a repair first (F-230). Refusals never become orders, so the only
handle on one was the id in a header on a response the caller had already closed; `GET
/api/trading/risk-decisions` now lists this account's gate runs with `measured: true` on an empty
ledger and 503 on an unreadable one. And when **every gate permitted and the broker call then failed**
— the stale-price case this stack actually produces — the permit was recorded before routing and the
failure carried no id at all. `_carry_decision_header` now attaches it without touching the status or
the body, so the permission the order never used is reachable from the refusal itself. Seven backend
tests pin those rules, including a full `place_order` run that permits six gates and then fails in
routing.

**`/trade`** no longer ends at one red line. Pressing Buy keeps the whole outcome: the server's own
words, the remedy list it returned, and — in place, under the ticket — the decision behind the
attempt, with its gate sequence. When the gates permitted and routing failed, the panel says so
explicitly: *"Every gate permitted. The failure came after the gates, so nothing was sent — the record
below is the permission the order never used."* That sentence exists because the alternative was a
"Refused" headline over a record titled "Permitted", which is true and unreadable.

**The inspector was rebuilt for narrow columns (F-231).** Dropped into the 330px ticket it had been
showing `b` for `buy` and cutting its own field table off. It now measures itself and stacks below
560px — record first, children below, fields full width — while keeping the split shape in a
workspace. Type was raised where it was unreadable: fields 13px, record titles 15px, floor paragraphs
13px, and the `ⓘ` glyph that rendered as a tofu box is now a drawn mark.

**Proof.** `orders-workspace-proof.mjs` **6/6** (canvas names the payload's counts; the refusal opens
from the book; `kill_switch` → *Against this request* at **L4/4**; the deepest level shows the run's
own hash; the gate's words survive; the strip agrees with the ledger). `trade-attempt-proof.mjs`
**6/6** (stays on `/trade`; `Refused — stale_price`; the server's message and remedy; `X-Risk-Decision`
present on a **409**; the record opens at **L3/3** inside the ticket). Frontend 14 + 6, backend 7.

**Honest limit.** This stack has no live price feed, so no paper order can fill: the browser proves
the *refusal* path end to end and the populated order branch is proven at unit level. The Pages
programme (F-41/F-37/F-35/WP-07) still covers every remaining page; `/orders` and `/trade` are two
more surfaces, not the programme.

### 0.41 2026-10-17 checkpoint (thirty-second) — the desk, and a drill that ends in the bytes

**`/dashboard`** now opens with *the desk*: equity, margin and daily P&L as figures; the six limits
as records with live usage where the endpoint supplies an exact reading; and the account's recent
gate runs. Height is the used share of a stated cap. A limit with no exact pairing — `risk_per_trade_cap`
today — is drawn flat and dashed with a usage record that says there was no reading, because a pillar
lifted to look busy is the defect this audit keeps finding.

It also **acts in place**: "Check a notional" computes capacity from equity × the size cap and the free
position slots, and says whether a number fits. The line states what it is — arithmetic over the
server's limits, not a gate decision — because the gates read market state this page does not.

**Depth.** `payloadTree` moved into the drill module and every order/decision record now ends in
`as recorded` → a field → a value. The tree's depth is no longer the depth of somebody's summary: it is
the depth of the JSON. The browser walks it to **L6/6** on `/orders` (order → decision → gate → request
→ payload → field) and **L5/5** inside the order ticket.

**Two defects fixed while proving it.** The inspector reset the reader to the root whenever its tree was
rebuilt — on a polling page, every few seconds (F-232). It now re-resolves the current path against the
new tree and keeps the place when it still exists. And the scene annotated by depth rather than size,
so the equity node went unnamed while a satellite got a plate; labels are biggest-first now, budgeted by
canvas width and clamped inside it, with a lateral "in this level" strip for reading sideways (F-233).

**Proof.** `desk-workspace-proof.mjs` **6/6** (payload counts, L4/6 to a value with a floor reason, a
paired limit's live reading and basis, an unpaired limit stating its absence, the headroom verdict both
ways, the halt badge from the payload). `orders` **6/6**, `trade` **6/6**, `registry` **5/5**, `portfolio`
**2/2** (empty book). Frontend 30 across the drill/desk suites.

**Still the programme, not a page.** F-41/F-37/F-35/WP-07 remain: `/trading`, `/operations`,
`/analytics`, `/risk-calculator` and the rest. The mechanism now exists — one adapter, one scene, one
inspector, payload depth — and the remaining pages are adapters over payloads the platform already
serves.

### 0.42 2026-10-17 checkpoint (thirty-third) — Operations operates

`/operations` was the clearest case of the owner's complaint: a hub of thirteen link cards under a
page called Operations. It now carries a **control plane** above the cards (the cards stay — Directive
C), and the console does the two things that page exists for: it reports the engine's state and it
changes it.

**Four states, not one light.** `paused` (an administrator pause), `halted` (kill switch), `running`,
`standby` are separate records with separate consequences written on them. `admin/dashboard-data`
reports `trading_halted` and `kill_switch` but has **no field for the pause** — so the console reads
`superadmin/engine/status` for that, and the Risk record says plainly that the two flags are not the
same control. A page that merged them would tell an operator the wrong thing about which control is
holding.

**It operates, and the order path agrees.** Pause and Resume are real calls, each confirmed with the
consequence spelled out and audited. The proof does not stop at the button: after pausing, a submitted
order is refused **503 "Trading is paused by an administrator."**; after resuming, the same order gets
**past** that gate and is refused **409 stale_price** — the honest next refusal in a stack with no
live feed. `operations-console-proof.mjs` **6/6**, including the CSRF token a real client must fetch.

**Not-ready modules are drawn, not hidden.** Four of the twelve report `false`; they sit on the floor,
dashed, labelled *not ready*, and the root record names them. Hiding them would have made the plane
look healthier than the server says it is.

**Proof.** 7 frontend tests for the two-halt rule, the dashed modules and the disabled-with-reason
controls; browser **6/6**; build clean; runtime invariants 0 errors.

### 0.43 2026-10-17 checkpoint (thirty-fourth) — analytics says what it does not know

`/analytics` was a hub of sixteen link cards; the pages behind it already returned everything a
working surface needs. The hub now carries a workspace above its cards (the cards stay): the equity
**line in space**, height being the sample's place in the observed range, every sample openable to
`as recorded → field → value` at **L5/5**, and the trades as records.

The rule it exists to hold is the audit's oldest: **a null ratio is unmeasured, not zero**. This
account has no closed trades, so `win_rate` is `null`, and the page says *"win rate unmeasured"* and
puts the reason on the field — *"no closed trades, so a win rate has no denominator. This is not 0%."*
A trade row with no P&L is counted in its own field and excluded from the win rate rather than scored
as a loss. The scene's only edge is the curve's own consecutiveness, because that is the one relation
the payload states by construction.

The window control re-counts honestly: every sample on this stack is inside 24h, so **1D equals ALL**,
and the proof says that rather than demanding a difference that would be a lie. It asserts the
control never invents samples.

**Also found and recorded:** `/trading` in `App.tsx` is a literal `<Navigate to="/trade" replace />`
— the exact case the owner's "not a redirect" rule names. It is logged as part of F-235's scope and is
the next piece of work, not something to leave implied.

**Proof.** 10 frontend tests; `analytics-workspace-proof.mjs` **5/5**; build clean.

### 0.44 2026-10-17 checkpoint (thirty-fifth) — the watchlist edits itself

`/watchlist` was a table with four controls per row and **every one of them left the page**. The board
above the table now does the work: add a symbol, remove it, set a threshold alert, and pause, resume or
delete a rule — each one a call the payload confirms afterwards. The table stays underneath (Directive C)
and now describes the same watchlist.

**Depth, on this page.** A symbol opens to its quote and its rules; a rule opens to the payload; the walk
continues `as recorded → conditions → 0 → threshold` — **L8/8**, verified with the inspector still on
`/watchlist`. The rule record carries the payload's own `threshold`, `status` and `notifies via`, and the
page states once, above the board, that an alert never places, closes or sizes an order.

**What the page refuses to invent.** `/api/watchlist/prices` returns `[]` on this stack, so every symbol
is drawn flat and dashed and labelled *no quote*; a record's price is `null`, never `0.00`. The board's
caption says *"no quote for 4 — drawn flat and dashed, not a price"*. An alert naming a symbol that is not
on the board is still shown and counted as off-board, because hiding it would make an orphaned rule
invisible. An unmeasured 24h change is neutral, not red.

**Two defects the live proof found (F-237), both repaired with failing-first tests.**
1. The first symbol added to an untouched watchlist persisted only itself. `GET` answers with the four
   `DEFAULT_SYMBOLS` while the table is empty; writing one symbol made the next read a one-row table.
   The proof printed `4 → 1 (+AUDUSD)`. The add now seeds the visible defaults first and answers `409`
   for a symbol already on the board — 3 backend tests, 2 failing before the fix.
2. Beneath a board drawing four symbols the table said *"Your watchlist is empty"*, because rows were
   built only from priced `items`. Rows now derive from `symbols` (price `NaN` → `—`), and proof W7
   checks the table lists every symbol the payload has.

**Proof.** `watchlist-workspace-proof.mjs` **7/7** (add/remove round-trip, alert create through the form,
L8/8 walk, pause → paused, resume → active, delete → 0 rules, table = payload); new frontend tests **11**
and the page's existing suite **58** — **69 passed** together; backend tests **3**; build clean. Screenshot reviewed at `live-evidence/watchlist-workspace.png`.

**Cleanup.** The probe alerts used while learning this API were deleted; `/api/alerts/` is `[]` and the
watchlist is back to its four symbols. The API was restarted to load the watchlist repair
(`hopefx-api-c6c4a715`); the engine is in **standby**.

**Next.** `/trading` is still a literal `<Navigate to="/trade" replace />`. Before touching it, reconcile
the owner's no-redirect rule with `frontend/src/test/route_names_match_their_surfaces.test.tsx`, which
pins that redirect as the intentional F-39 fix (`expect(routeLine('/trading')).toContain('to="/trade"')`).
Do not break that test without a replacement decision.

### 0.45 2026-10-17 checkpoint (thirty-sixth) — the alert rules become records

`/alerts` created and listed rules, and every fact a reader needs — what a rule watches, how it
notifies, whether it has ever fired — lived only in the list's columns. An **alert board** now sits
above the form and the list (both stay; Directive C): each rule is a mark whose height is the number
of firings the engine recorded, and the mark opens in place to its conditions, its firings and the
payload the endpoint sent.

**Depth, on this page.** rule → `Conditions` → `condition 0` → `as recorded` → `type` — **L6/6**,
with the inspector still on `/alerts`. The rule pauses, resumes and deletes where it is read; the page
dispatches `hopefx:alerts-changed` after its own writes, so the list and the board cannot drift while
both are on screen. A rule that has never fired says *"none recorded"* and its floor says the engine
**recorded no firing** — it does not claim the price never crossed. A firing whose rule was deleted is
kept and labelled as off-board; deleting a rule does not un-fire it (unit-tested; this stack has no
recorded firings, so the live page states the empty history rather than drawing one).

**A defect the proof found (F-239).** The scene that opens on an empty board **never painted when its
first record arrived**. `SpatialScene` attached its `ResizeObserver` and `IntersectionObserver` on first
mount, when the empty state means the wrap element does not exist; the canvas that appeared with the
first rule kept `size` 0×0, so the draw effect returned on every pass. The board's aria label read
`1 rule` over a fully transparent 802×398 canvas — ink 0. The observers now re-attach when
`nodes.length > 0` flips, and the proof requires ink after creation instead of trusting a label.

**Proof.** `alerts-workspace-proof.mjs` **6/6** — empty board states it is empty; a rule created
through the page's own form lands in the payload and the board draws (ink 168); L6/6 walk to
`price_above`; pause → paused, resume → active; "none recorded" shown; delete → 0 rules. Tests **10**
new; seven files together **191 passed**; build clean. Screenshot reviewed at
`live-evidence/alerts-workspace.png`.

**State.** `/api/alerts/` is `[]` after the proof; the engine is in **standby**; API still
`hopefx-api-c6c4a715`.

**Next.** `/trading` is still the literal redirect; the pinned test in
`frontend/src/test/route_names_match_their_surfaces.test.tsx` must be reconciled before it is touched.

### 0.46 2026-10-17 checkpoint (thirty-seventh) — /trading is the terminal, not a redirect

`/trading` was the one route that was literally `<Navigate to="/trade" replace />` — the exact case
the owner's "not a redirect" rule names. The URL a reader arrived at was rewritten, the history entry
was replaced, and the census could not measure the page because it left before the first click.

**The reconciliation.** The pinned test in `route_names_match_their_surfaces.test.tsx` was asserting
the *implementation* (a `to="/trade"` redirect), not F-39's requirement (a trading request must never
be answered with a chart page). `/trading` now **renders the same `Trade` element in place** — one
implementation, no second ticket, no redirect. The test was rewritten with the replacement decision
recorded in its body: it now asserts the route contains `<Trade />`, contains no `Navigate`, and no
longer points at the chart alias. F-39 stands, and so does the owner's rule.

**Proof.** `trading-in-place-proof.mjs` **3/3** — `/trading` and `/trade` produce the same h1
("Trade"), the same subtitle ("Real-time execution — market, limit and stop orders") and both mount
the `Order side` control; the URL stays `/trading` after load and after the page settles. Route test
**5 passed**; build clean; screenshot at `live-evidence/trading-in-place.png`.

**Next.** The census-worst pages: `/wallet` (7 undeclared departures), `/intelligence` (6), `/pnl` (6),
`/replay` (6). Replay must be reconciled with issue #387 rather than duplicated.

### 0.47 2026-10-17 checkpoint (thirty-eighth) — the wallet will not reconcile what was never compared

`/wallet` was the census's worst page (seven undeclared departures). Every question it raises — is the
balance real, what backs it, what does the plan grant, what is on file — was answered by leaving the
page or not at all.

**What the payload actually says.** `GET /api/billing/balance` → `{"balance": 100000.0, "frozen": 0.0,
"pending": null, "currency": "USD", "balance_known": true, "source": "broker", "ledger_balance": null,
"sources_agree": null}`. `GET /api/billing/transactions` → `{"transactions": [], "total": 0}`.
`GET /api/billing/subscription` → tier and plan `free`, status `active`, features `["paper_trading"]`.
`GET /api/billing/payment-methods` → `{"methods": []}`. The two figures a wallet exists to reconcile
were published with **no comparison**: `sources_agree` is `null`, not `true`, and the ledger has no
entries to compare against.

**The board.** Four records on one scene: the broker balance (with `broker · not compared` as its
metric), the plan (`free · active`), the ledger (`no entries · ledger silent`) and the methods
(`none on file · no method`). Absence is drawn as a record, not as blank canvas — and the empty
records are `measured: false`, so they render faint and are labelled "declared". **No edge is drawn
between balance and ledger**, because an edge is an assertion and there was nothing to assert; the
strip under the board says "not reconciled" and the Balance record renders `sources agree —` with the
source note *"The ledger published no balance, so nothing was compared."* The ledger's floor states:
*"A balance with no ledger entries is the broker's statement, not a reconciled ledger — and this page
will not present it as one."*

**Depth, in place.** `wallet → Plan → Features → paper_trading → as recorded` — **L5/5** — with the
payload's unmeasured fields (`pending`, `ledger balance`, `sources agree`, `started`, `ends`) listed
as *UNMEASURED* at the deepest record rather than as zeros. The only control is **Re-read**, which
refetches the four statements and moves the read stamp; the hero, deposit/withdraw forms and tabs
below it are untouched (Directive C).

**A control that was dead on five surfaces.** The scene's `onSelect` set a record key, but
`DrilldownInspector` treated its `initialPath` as a mount seed only — so clicking a node after mount
changed nothing. `focusPath` is now a distinct, imperative prop applied when its path key changes;
desk, watchlist, alerts, operations, analytics and the wallet all pass it. The five earlier proofs
were re-run after the change: watchlist **7/7**, alerts **6/6**, desk **6/6**, analytics **5/5**,
operations **6/6** — no regression.

**Proof.** `wallet-workspace-proof.mjs` **6/6**: label repeats the payload ($100,000.00 · 0 ledger
entries · free · 0 payment methods, ink 242); the ledger floor states the silence and the chip says
"not reconciled"; the five-level walk lands on `as recorded` for `paper_trading`; Balance shows
`sources agree —` with the reason; Re-read took `/billing/balance` reads 3 → 4 and the stamp
08:52:53 → 08:53:05 without moving money; the figure appears 4× and the URL stays `/wallet`. Tests
**6** new (reconcile, no edges, absence records, 5-level walk, floor text, focusPath) — the drill
suite together **20 passed**; wallet-touching page suites **145 passed**; build clean. Screenshot
reviewed at `live-evidence/wallet-workspace.png` after relaying the four nodes so every plate fits
(the first layout dropped the methods label, leaving a dot whose record could not be read).

**State.** `/api/billing/*` unchanged; watchlist at four symbols; `/api/alerts/` empty. API still
`hopefx-api-c6c4a715`. Next: `/intelligence` (6), `/pnl` (6, engine not started), `/replay` (6, must
be reconciled with issue #387 rather than duplicated), then the remaining alias routes.

### 0.48 2026-10-17 checkpoint (thirty-ninth) — the console opens on its sources

`/intelligence` was second-worst in the census (six undeclared departures). `useAICommandCenter` polls
**nine** authoritative slices, and the console showed five of them as coloured words on a strip. A
degraded slice could not be interrogated: no endpoint, no age, no payload, no reason.

**The mesh.** Full width above the workspaces, nine nodes. Size is the payload each returned (capped),
a slice that did not answer is faint with `no answer` as its metric, and the strip under the board
counts `9 sources · 9 ready · 0 degraded · read 09:03:19`. The record groups the slices **Ready /
Degraded / Loading** and every source opens in place to its endpoint, last read, payload shape, error
and the payload **exactly as returned**. No edge joins two sources: the console records no verified
delegation between them, and the root record says `relations drawn 0` with the reason.

**Proof.** `intelligence-mesh-proof.mjs` **5/5** — ink 442; the label counts `9 sources polled, 9
ready, 0 degraded`; the walk reaches `Command center → Ready → ML health → as recorded → oos_accuracy`
at **L5/8** with the payload's own `oos_accuracy = 0.5734`; all nine endpoints answered **200**, so
there was no Degraded group to open (the refusal path is pinned in the unit suite); `Re-read all`
took `/trading/prices` reads 2 → 3; the strip and the record both state that no relation is drawn.
Tests **6** new, **26 passed** across the four console files (10 pre-existing skips). Screenshot
reviewed at `live-evidence/intelligence-mesh.png` (dark and light tokens both coherent).

**A limit stated, not hidden.** At nine nodes on a 1030 px canvas the plate pass places **eight**
names; the ninth node is a dot until it is clicked (selection always wins a plate) and it is named in
the record list above it. The pass was widened while doing this — budget 4/7/10 (was 4/6/8) and nine
candidate slots (was three) — and the wallet, watchlist and alerts boards were re-run afterwards at
**6/6, 7/7, 6/6**; desk **6/6** and analytics **5/5** re-ran clean. One operations run returned
**5/6** between two **6/6** runs and its output was not captured; the pause/resume proof has an
unresolved timing flake that is noted rather than papered over.

**State.** All nine console endpoints answer 200; the engine is in **standby**; watchlist at four
symbols; `/api/alerts/` empty. Next: `/pnl` (engine not started — every series empty, which the page
must state) and `/replay` (reconcile with issue #387 rather than duplicate it).

### 0.49 2026-10-17 checkpoint (fortieth) — P&L that says the engine has not started

Live: `/api/pnl/summary` → `equity: 0, starting_equity: 0, total_fills: 0, win_rate: null,
sharpe_ratio: null`, note **"Engine not started. No closed trades in DB yet."**; equity curve,
drawdown curve, trade log and open positions all `[]`. The page showed four "Not enough data"
charts and eight dashes — true, but it did not distinguish a **null ratio** from an **empty series**,
and it gave nothing to open.

**The board.** Eight records above the charts: equity, return, win rate, Sharpe, max drawdown, fills,
curve points, open positions. Size and tone follow the payload; `win rate · null` and `sharpe · null`
are labelled `unmeasured`, the empty series are `0 points · empty`, `0 fills`, `0 open`. The root
record carries the engine note verbatim. Walk: `P&L → Returns → Win rate → as recorded → win_rate` —
**L5/6** — ending on `null — the source returned no value` with the reason; `P&L → Records → Trade log
→ as recorded → entries` ends on **0** with *"Zero observations… nothing was extrapolated to fill the
curve."* `Re-read` refetches all five endpoints; the four charts, the auditable trade log and the
export controls below are untouched.

**A crash found by the existing matrix (F-244).** After the board landed, `f1_runtime_failure_matrix`
printed `?` for `PnLDashboard` in every state: `fmtUSD` called `toLocaleString` on a value the test
double does not supply, and one malformed field took the whole page down. Both helpers now return
`—` for a non-finite value. The row now reads `differs, differs, differs, IDENTICAL, IDENTICAL` like
its peers; the matrix is **73 passed** and logs no unhandled error.

**Proof.** `pnl-workspace-proof.mjs` **6/6** — ink 221; label repeats `$0.00`, `0 fills`,
`0 open positions` and the note verbatim; L5/6 to the null; the empty series ends on zero
observations; root at L1/6 lists Returns and Records; `Re-read` took `/pnl/summary` reads 2 → 3;
`$0.00` appears seven times and the URL stays `/pnl`. Tests **5** new; page suites **125 passed**
across four files; build clean. Screenshot reviewed at `live-evidence/pnl-workspace.png` — after
switching the board to full width and a two-column layout, **all eight plates place**.

**State.** Engine in **standby**; zero fills; win rate and Sharpe null by the engine's own note. Next:
`/replay`, reconciled with issue #387 rather than duplicated.

### 0.50 2026-10-17 checkpoint (forty-first) — the replay list was empty over a full payload, and the fix exposed the crash behind it

`/replay` had two defects stacked on top of each other, and the second could not be seen until the
first was fixed.

**F-245 — an empty state that was not true.** Driving the page's own form answered `POST
/api/replay/sessions` **200** (`replay_2_1792229036`) while the page still read *"No replay sessions —
Create a session to replay historical market data"* and the board beside it said *"2 sessions"*. The
query read `data.sessions`; the endpoint returns a **bare array**. `.sessions` was `undefined`, the
page fell back to `[]`, and every record below it described an absence that did not exist. The query
now accepts either shape, and one regression test pins the bare array.

**F-246 — the crash the empty state had been hiding.** With rows finally able to render, the page
threw `TypeError: Cannot read properties of undefined (reading 'slice')` and the ErrorBoundary
replaced it with *"Something went wrong"* — which is why the proof could not find the board and why
only the empty state had ever been seen. `SessionCard` printed `session.start_date.slice(0, 10)`, but
the list payload has **no window fields**: its keys are `created_at, current_bar, current_price,
equity, pnl, session_id, status, symbol, timeframe, total_bars`; `start_date`/`end_date` exist only on
the detail payload. The card now prints **"window not in list payload"** and `—` for a non-finite
P&L, and the detail-fed player above it shows the real window. Three tiers, each stating what it knows:
list summary → detail → player.

**The board.** Mounted above the create form: one scene, one plate per session, sized by the session's
bar budget (`min(17, 7 + total_bars/120)`), tone by status. The no-bars copy was made honest in the
same pass — *"no bar array in this payload · engine total 4345 bars"* — because the list summary
carries a bar **count**, not bars, and the old wording let a trimmed payload read as an empty one. Walk:
`Replay → Idle → XAUUSD · H1 → payload — arrays elided → symbol` — **L5/5** — ending on `string ·
XAUUSD`. Step 1, Run 10, Play, Pause and Delete act from the session record with that session's id
(the guard is an exact two-segment match, `sessionIdOf`); step and run invalidate the session list so
the plate and the payload move together. The strip states the standing fact: *"practice only — no order
reaches a broker"*.

**Proof.** `replay-workspace-proof.mjs` **5/5** — R1 board and list agree on the payload (ink 168,
label with the counts, empty state absent); R2 five levels to the payload symbol; R3 a session created
through the page's own form appears in all three places (2 → 3); R4 Delete acts from the record and
the payload returns to its baseline of 2; R5 the URL never leaves `/replay`. Screenshot
`live-evidence/replay-workspace.png`. Tests: 24 across three files (8 + 11 + 5 new), tsc and eslint
clean, build clean.

**State.** Live sessions: 2, both XAUUSD H1 idle (`replay_1_1792229024` 4345 bars, 100 000 equity;
`replay_2_1792229036`). Next: the remaining pages on the census list, each rebuilt as an operating
surface rather than repaired text.

### 0.52 2026-10-17 checkpoint (forty-third) — settings states the account, and every record acts where it stands

`/settings` is thirty-nine tabs of forms over twelve stored objects. Read as a page, it says "manage
things". Read as a state, the superadmin account is: **two-factor off**, **no API key**, **no
notification channel**, a **free plan with one granted feature**, a **paper broker with no key**. None
of that was visible without opening each tab, and the census measured six undeclared departures and
two dead clicks on the page.

**The board.** Twelve records on one scene, four domains receding in depth — Account, Access, Desk,
Preferences. A plate is large when its record holds many fields, faint when the source did not
answer, and red when it belongs to the attention list (two-factor, notification channels, API keys).
Each record carries a `note` field with the reason the silence matters, because the inspector's floor
text only renders for a record with no children.

**Depth and action.** `Settings → Access → Two-factor → as recorded → enabled` is **L5/6**, ending on
`boolean · false`; `Settings → Account → Plan → as recorded → features → 0` reaches `string ·
paper_trading`. Every record carries the tab it belongs to, and the action **switches the panel on
this page** — `?tab=security`, pathname unchanged, board still mounted. No edge is drawn: the
plan→tab gate is computed in the client, and the root record says `relations drawn 0`.

**An engine change the board needed.** Twelve plates on a wide canvas kept only ten names because the
annotation budget was a constant ladder (4 / 7 / 10) tuned for eight plates. The cap now grows with
the canvas width and the collision pass still drops anything that would overlap, so a raised cap can
only add labels that fit. The four boards that depend on the surface were re-proven after it: wallet
6/6, P&L 6/6, console 5/5, replay 5/5.

**Proof.** `settings-workspace-proof.mjs` **5/5** — twelve sources drawn and counted (ink 373); the
two-factor record opens at L3, states `enabled no` and the reason; its action switches the panel and
the path stays `/settings`; the walk reaches L5/6 on `boolean · false`; the URL never leaves. Tests
**6** new; tsc and eslint clean; build clean. Screenshot reviewed at
`live-evidence/settings-workspace.png`.

**State.** Stored theme is `dark`, plan `free`, practice broker, no credentials. Next: the remaining
census pages, each rebuilt as an operating surface.

### 0.53 2026-10-17 checkpoint (forty-fourth) — the superadmin's address serves the console

`/superadmin` was `<Navigate to="/master-control" replace />`. It is not a typo alias: `Login.tsx`
returns it for the role, `NotFound` and `Onboarding` default to it, and `AdminPanel` and
`SystemReliability` link to it — so every superadmin arrival was rewritten before the first paint,
and the census measured the dashboard twice while `/superadmin` was never measured at all.

It now renders the same `SuperAdminDashboard` element under the existing `superAdminOnly` guard. One
implementation, no second console, no redirect; F-240's replacement decision is unchanged. Proof
`superadmin-in-place-proof.mjs` **4/4**: same h1 and 24-section count as `/master-control`, the path
stays `/superadmin` at load and after settling, and the Users section opens at `?section=users` — 3
users loaded, the kill switch and refresh controls on the same page, no route change. Route test
**6 passed** (one new). Screenshot `live-evidence/superadmin-in-place.png`.

### 0.54 2026-10-17 verification checkpoint — sixteen proofs, one pass, 83 checks

The annotation-budget change in `SpatialScene` (the label cap now grows with canvas width) touches the
surface every board shares, so the boards were not trusted from their original commits. All sixteen
browser proofs were run one after another against the same served bundle at `006d22706`:

    registry 5/5 · positions 2/2 · orders 6/6 · desk 6/6 · operations 6/6 · analytics 5/5
    watchlist 7/7 · alerts 6/6 · trade attempt 6/6 · /trading in place 3/3 · wallet 6/6
    console 5/5 · P&L 6/6 · replay 5/5 · settings 5/5 · /superadmin in place 4/4

**83 checks, 0 failures.** The lines are saved verbatim in
`audit-2026-10/browser/proof-run-2026-10-17.txt` so the claim can be checked rather than taken on
trust. This is a verification pass, not a new finding: no register row changes, and the open rows
remain the seven the register lists (F-35, F-41, F-36, F-40, F-37, F-79, F-208's aggregate).

### 0.55 2026-10-17 checkpoint (forty-fifth) — the control room states the gate

`/master-control` is where a superadmin lands, and it is the page whose sections can halt the engine.
It could not answer the first question an operator asks — *is this armed?* — beyond a red badge. The
gate's own payload was explicit: `allowed:false` with nine checks, four passing and five failing,
each with a sentence. The board now opens on that refusal: gate at the centre, engine, kill switch,
accounts, alerting, brokers and flags around it.

**Depth.** `Master control → Live-trading gate → as recorded → checks → oos_accuracy → message` is
**L6/6**, ending on *"OOS accuracy 0.573 < threshold 0.600 (n=2016). Retrain: …"*; the paper clock's
`0.0/30 days` and the missing-model refusal sit on the same level list. An alerting endpoint that
cannot measure is `measured:false` with its reason, never a zero.

**Read-only by construction.** Nothing on the board arms, releases or fires: the records state, and
each action opens its section **on this page** (`?section=trading-engine`, pathname unchanged). No
edge is drawn — the payload records no delegation, and the gate's `checks` object is containment.
Root record says `relations drawn 0`.

**Proof.** `control-room-proof.mjs` **5/5** — ink 320; label *"live-trading gate refused · 5/9,
engine standby in paper mode, kill switch clear, 3 accounts"*; the gate record at L2 with `allowed
no` and the paper-clock sentence; six levels to the OOS text; the action opens Trading Engine in
place; the URL never leaves `/master-control`. Tests **5** new; tsc and eslint clean; build clean.
Screenshot `live-evidence/control-room.png`.

With it, today's browser run is **17 proofs, 88 checks, 0 failures** (the sixteen-proof artifact now
names this one as the seventeenth).

### 0.56 2026-10-17 checkpoint (forty-sixth) — the book reads one payload, and the suite is honest again

The order book was a second reader. `OrderBookWorkspace` fetched `/api/trading/orders` at `limit:100`
while `Orders.tsx` had already fetched the same endpoint at `limit:50&offset=page*50`; the board and
the blotter were two answers to one question. Worse, the board rendered its own loading and failure
states independently: before the page's first read it wrote "no orders", and after a failed read it
still drew an empty book — the F6 shape this repository has a rule about ("could not load" is not
"there is nothing there").

The board now accepts the rows the page already holds (`orders`), plus `loading`. When the page has
not finished its first read the board says **"Reading the book and its decisions…"**; when the page's
read failed the section is not mounted at all, because an empty book would be a claim the page cannot
make. Mounted standalone — the component's own contract — it still fetches, so nothing was removed
(Directive C).

The full suite is green for the first time since the orders commit: **4 742 tests, 4 715 passed,
0 failed, 27 skipped**, rc 0. Getting there required repairing the verification layer, not the
product, in four places:

* `orders_truthful_state` and `wp10_saved_views_on_the_orders_blotter` rendered `Orders` with no
  `QueryClientProvider` — the provider the application always mounts. They died with *"No QueryClient
  set"* at the board, not at any assertion.
* `trade_positions_are_operable` set `wsStatus:'connected'` and omitted `prices['XAU/USD']`.
  `selectFeedLive` therefore returned **false** — correctly: missing price data is unknown, not
  healthy (S10-01) — and `PositionsTable` **correctly** refused to confirm positions. The fixture
  contradicted the contract; every downstream flow was untestable until it carried a quote.
* `pages_enterprise_new` and `replay_empty_state_and_failures` both tripped over two elements named
  "New replay session": the empty-state button and the form heading. The empty state now says
  **"Create the first session"**, which is also the better label; the tests query the heading by role.
* The acknowledgement trail is `role="alert"`. It is the one statement of what the platform did with
  an order, so a screen reader should hear it; the test that asks for it was asking for the right
  thing.

Baseline evidence, so this is not called a regression: a worktree at `78b71f0a3~1` reproduced
**55 passed / 14 failed** across the same five files, and `pages_enterprise_new` failed there for the
same duplicate-name reason. The 14 failures were already in the tree; the orders commit added the
`QueryClient` ones.

Proof after the change: `orders-workspace-proof.mjs` **6/6** (0 orders, 28 decisions, 8 refusals,
walk to L6/6) and `replay-workspace-proof.mjs` **5/5** (2 sessions, create 2→3, delete 3→2). Build
rc 0; tsc and eslint clean.

### 0.57 2026-10-17 checkpoint (forty-seventh) — `/nuclear` names its two risk feeds, and the empty chart says so

`/nuclear` was carrying two answers to one question. The strip said `GEOPOLITICAL RISK 0/100 ·
NORMAL`; the right-hand panel said `GLOBAL RISK 100/100 · STRONGLY BULLISH`. The first was not even
a gauge: with `gauge === null` the banner fell back to `severity × 10` and printed it under `/100`
with nothing to distinguish it. The second came from `/api/news/geopolitical/assessment`. Neither
said which feed it stood for.

The page now opens on a board built from the same store the panels read plus the same assessment
query (`queryKeys.geoAssessment()` — one request, two readers). Six records: supervisor, world
monitor, gauge, socket, chart, protection. The walk `World monitor → Russia–Ukraine war → as
recorded → risk` reaches the payload's own `100` at **L5/7**, in place. Between the two scores the
board draws **no edge** and says why: no payload relates them, and it does not average them.

The chart was the other visible hole. With the socket up and 8 status snapshots delivered — no
price, no OHLCV — `NuclearCandleChart` drew a black rectangle. It now renders a card inside the
chart area (`[data-testid="chart-empty-state"]`): how many snapshots arrived, that there is no price
or OHLCV, and that the chart stays empty rather than drawing another source's numbers, with **Open
the socket record** scrolling to the board. The card is only mounted when there are no candles and
no price, so it never sits over a drawing.

A layout defect was measured while placing it: `height: '100%'` on the dashboard inside an
`overflow: auto` column with an auto height resolved the chart's wrapper to **8 729 px**, which put
the card five screens below the fold. The wrapper is now a bounded flex column (`flex: 1;
minHeight: 0; overflow: hidden` above the dashboard); the chart measures 722 px and the card is
where the candles would be. The lesson is in the finding: a percentage height inside an auto-height
parent is not a fit.

The banner marks its own fallback: `GEOPOLITICAL RISK · DERIVED` and `≈0/100`, with a title saying
it is `severity × 10`, not a gauge reading. A null gauge on the board is `—/100`, never `0`.

**Proof.** `nuclear-workspace-proof.mjs` **6/6**: N1 ink 335 with the sentence naming both feeds and
the gauge's absence; N2 L5/7 to `number · 100`; N3 the chart card; N4 no buy/sell/close/arm/release
control on the board; N5 URL stays `/nuclear`; N6 board score equals the endpoint's. Tests **7** new
(`a_nuclear_board_separates_two_risks.test.tsx`), plus four existing nuclear-adjacent suites: 49
passed. tsc, eslint and build clean. Screenshots `live-evidence/nuclear-workspace.png` and
`live-evidence/nuclear-empty-chart.png`.

**Full suite, and one flake worth naming.** At `e25dffd38` the frontend suite is **4 749 tests ·
4 722 passed · 0 failed · 27 skipped** (rc 0). One earlier parallel run on the same tree reported
33 failures across five files — `trade_positions_are_operable` alone showed 13 — while every one of
those files passed in isolation (23/23) and the next full run was clean. That run is recorded as a
flake under load (worker memory), not as a repaired defect: nothing in the tree changed between the
two runs except documentation.

### 0.58 2026-10-17 checkpoint (forty-eighth) — `/correlation` stops turning a failed fetch into a signal

The page had two honest payloads and one dishonest card. `GET /api/advanced/cot-sentiment` answered
**200** with `unavailable:true, stale:true, report_date:""` and zeros; the page's `CotData` did not
model those flags, so it printed `NEUTRAL`, three zeros and a full-width **Trade XAU/USD — NEUTRAL**
button that carried a short signal to the ticket. A failed weekly fetch had become a direction.

The board opens the page from the two responses the cards already fetched — request, window,
universe, insights, COT. Depth: `Universe → EUR_USD → as recorded → in_symbols_missing_data` =
**L5/5** to the payload's `true`; `Request → as recorded → note` = **L4/5** carrying the server's
own sentence. Four windows act on the page (`Read 90d here` re-reads and the board follows the new
payload — the census had those clicks changing no visible figure). Edges are provenance only:
request → universe, universe → each of the five named symbols; **no symbol-to-symbol edge** exists
because no pair was measured, and no edge joins the COT report to the matrix.

An unavailable report is `measured:false`, has its own `cot-unavailable` card that quotes the
server's reason and says the zeros are placeholders rather than positions, and suppresses the trade
button. An available report still renders the full card, and the switch is `available` on the
record, not a guess from the numbers.

**Proof.** `correlation-workspace-proof.mjs` **6/6** (K1 ink 456 with the sentence naming the
window, five symbols and the unavailable COT; K2 L5/5; K3 L4/5; K4 window 90; K5 the card; K6 URL).
Tests **14** new plus the five F-189 guards: **19 passed**. tsc, eslint, build clean. Screenshot
`live-evidence/correlation-workspace.png`.

**Environment.** The sandbox was re-created between checkpoints: `.venv`, `node_modules`, `.env`,
`static/` and the database were all gone, and the checkout had drifted to `a1e4036`. Recovery was
`git reset --mixed 622aa19aa` (the pushed tip — the tree then matched it, leaving only the two
untracked census artifacts), `pip install -r requirements-ci.txt` minus `hdwallet` (its transitive
`ed25519-blake2b` has no wheel here), `npm ci`, `scripts/bootstrap_dev.py`, the fakeredis stand-in
with `.env`'s own password, and `uvicorn`. `npm ci` in `audit-2026-10/browser` cannot run — that
directory has a `package.json` and no lockfile — so the harness is installed with `npm install`;
recorded in the handover so the next session does not rediscover it.

**Full suite after `/correlation`.** **4 763 tests · 4 736 passed · 0 failed · 27 skipped**, rc 0 —
the fourteen new board tests plus the five F-189 guards are in that count.

### 0.59 2026-10-17 checkpoint (forty-ninth) — the drill-down's structural ceiling is gone

The owner's complaint was precise: *“a click the drill down … doesn’t drill down to the depth that I
want.”* Rebuilding pages one at a time kept fixing it locally and never structurally, because the
depth was bounded by the payload's shape — a source with four flat fields ended at level two. Every
figure, though, arrived through a request whose method, path, parameters, status, duration and size
are all known, and none of it was kept.

**`hub/spatial/provenance.ts`** is a ring buffer of the last 160 exchanges, fed by one interceptor
pair in `hooks/useApi.ts`. It records the method, path, **redacted** parameters, status, duration,
bytes, request id, content type and the payload's *shape* (kind, top-level keys, count) — never a
body, never a credential. A parameter named `token`, `api_key`, `secret`, `password`, `sig` or
`signature` is stored as `•••`; the credential headers are counted and not copied. A test asserts
the secret never appears in the record.

**`exchangeDrill()`** turns that into five levels: exchange → request → parameter / response →
body → field. Because the exchange is always there, **any** payload reaches at least five levels,
and an empty one reaches four.

**`hub/spatial/autoScene.ts` + `components/system/PayloadWorkspace.tsx`** remove the other
bottleneck: a page now describes the endpoints it already reads — id, label, endpoint, state, error,
payload — and gets the same scene-and-inspector surface every hand-built board has, with the
exchange under each source. No new request is made; the page's own reads are the only ones.

`payloadTree` also stopped conflating absence: an empty array now reads *“array · 0 entries — an
empty answer, not a failure”* and its floor says so, where a null still means the source did not
answer.

Two routes mounted in this pass, both previously un-rebuilt:

* **`/geopolitical`** — world monitor + assessment. `Assessment → key_events → 0 → title` = **L5/9**
  ending on *“Russia–Ukraine war: ongoing large-scale armed conflict”*; the exchange under it
  records `200 · 938 ms · 10016 bytes`.
* **`/calendar`** — upcoming events + auto-pause (the configuration the header already shows).
  `Upcoming → body → payload → record → title` = **L6/7**; exchange `200 · 58 ms · 266 bytes`.

**Proof.** `auto-board-proof.mjs` **8/8**. Tests **12** new
(`the_exchange_ledger_gives_every_board_depth.test.tsx`). Full suite **4 775 · 4 748 passed ·
0 failed · 27 skipped**. tsc, eslint, build clean. Screenshots
`live-evidence/geopolitical-workspace.png`, `live-evidence/calendar-workspace.png`.

### 0.60 2026-10-17 checkpoint (fiftieth) — five more surfaces, and two lies the new boards told

**Five routes mounted on the generic mechanism**: **`/journal`** (trades · statistics · mistakes),
**`/research`** (notebooks · templates), **`/performance`** (summary · equity curve · trades · the
week), **`/news`** (sentiment · feed) and **`/signals`** (feed page · publishing status). Each is
built by an exported pure function so the contract is testable without a browser: `journalBoardConfig`,
`researchBoardConfig`, `performanceBoardConfig`, `newsBoardConfig` and `signalBoardConfig`.

**F-255 — a workspace is not an action.** The first mounting matched a line of whitespace and put
`<PayloadWorkspace>` inside `PageShell`'s `actions={<><button …>` prop: the board became a child of a
`BUTTON`, **39 063 379 px** wide with a **2 343 807 px** canvas, clipped by `overflow:hidden`, and
painted nothing. The header still said `3/3 answered`, so every text assertion passed. The board is
now inserted after the shell's **opening tag** (found by scanning for the first `>` at brace depth
0), and `SpatialScene` no longer lets a canvas measure itself: the canvas is absolutely placed inside
a `width:100%; min-width:0` wrapper, and the draw effect stops writing pixel sizes onto the element.
As a side effect the old `canvas.style.width = size.w + 'px'` feedback loop — the wrapper measured the
canvas the canvas had just widened — is gone by construction.

**F-256 — provenance may not borrow.** `/performance` defers the weekly read to its weekly tab, so on
the overview that source is `loading` with no data; its record nevertheless showed
`http status 200 · duration 2822 · bytes 155 · request id 62cb5e26…` and a `GET
/api/performance/account/weekly` node, because `latestExchange` matched on path alone and another
page had called that path earlier. `latestExchange(prefix, match?)` now narrows by outcome, and
`autoScene.exchangeFor` applies one rule: **ready** may claim the last success, **error** the last
failure, **loading** nothing. A deferred door says *“still reading”* and carries its reason as a
field (`read when the weekly tab opens`) instead of a body it never received.

**Proof.** `five-board-proof.mjs` **12/12** — J1 ink 317, `3/3 answered`; J2 **L5/6** on `win_rate 0`;
J3 exchange `200 · 172 ms · 135 bytes`; R1 ink 247 `2/2`; R2 **L7/8** on *“Strategy Development
Templ…”*; P1 `3/4` with the deferred week named; P2 **L6/6** on `100000`; N1 ink 324 `2/2`; N2
**L5/6** on `overall_score 0`; S1 ink 322 `2/2`; S2 **L5/6** on `opted_in false`; X1 URL unchanged.
`auto-board-proof.mjs` re-run **8/8** after the provenance change. Tests **20** new
(`five_boards_read_the_answer_the_page_holds.test.tsx`). Full suite **4 795 · 4 768 passed ·
0 failed · 27 skipped**. tsc, eslint, build clean. Screenshots
`live-evidence/{journal,research,performance,news,signals}-workspace.png`, `live-evidence/five-board.json`.

Still open: F-41, F-37, F-35, WP-07 and the remaining un-rebuilt high-count routes
(`/this-page-does-not-exist` 7/1/8, `/upgrade` & `/pricing` 6/1/8, `/landing` & `/` 6/0/8,
`/mobile` 5/2/7, `/login` 5/2/8, `/register` 4/2/7, `/2fa-setup` 4/3/8, `/privacy` 4/1/5,
`/checkout` 4/1/7).

### 0.61 2026-10-17 checkpoint (fifty-first) — the public pages, and the page that was never the page

Six more routes now open on the same board: **`/pricing`**, **`/upgrade`**, **`/`**, **`/landing`**,
**`/login`**, **`/register`** and **`/this-page-does-not-exist`**.

**F-257 — `/pricing` was a Jinja template.** `core/page_routes.py` registered `GET /pricing`
returning `templates/pricing.html` (22 572 bytes), so the built `PricingPage` — live catalogue, FAQ,
plan board, checkout CTAs — was unreachable, while `/upgrade` rendered it. The two routes therefore
showed different prices for the same plans. The legacy route is removed; `_SPA_ROUTES` already lists
the path, so the shell is served. The pinned-collision test that had recorded this as *“a product
call”* now records it as resolved, and the one remaining page collision — `/mobile`, where the
mobile API v2 sub-app holds the path for its websockets — is written down with its trade-off rather
than silently moved.

**F-258 — `fetch` bypassed the ledger.** `/` and `/landing` read four public endpoints with raw
`fetch`, which the axios interceptor never sees. `exchangeFetch()` records those reads with the same
ledger and the same redaction (shape from a clone; body never kept), and preserves the exact call
shape so a caller's spies still see what it passed. The landing board reads the prices snapshot and
the platform result the page already shows — one `usePlatformStats` instance, shared by the stats bar
and the board.

**F-259 — a 401 was not a failure.** `/api/auth/me` answers a stranger `401 Not authenticated`; the
board would have painted that as a red *“read failed”*. `SourceState` now has **refused** (the server
answered, and the answer was no) beside **error** (the read did not complete). A refusal keeps its
exchange — status, duration, body — so the drill reaches `detail: Not authenticated` at **L5/6**, and
the scene sentence reads `This session refused (401)`. `sessionBoardConfig` + `useSessionAnswer` give
`/login`, `/register` and the not-found page one honest read, through `exchangeFetch` rather than the
axios 401 machinery (which exists to defend a session, not to be triggered by a public page).
`describeAuto` now puts `config.subtitle` into the canvas sentence, so the address a 404 failed to
resolve is heard as well as seen.

**Proof.** `public-board-proof.mjs` **12/12** — P1 ink 270 `2/2`; P2 **L7/9** on *“Starter”*; P3
`200 · 70 ms · 4796 bytes`; U1 the same board on `/upgrade`; L1 ink 370; L2 **L5/7** on `null`;
A1 ink 125 `refused (401)`; A2 **L5/6** on `Not authenticated`; A3 `/register`; A4 the not-found path.
Tests: **9** (`the_public_pages_keep_their_own_provenance.test.tsx`), **8**
(`a_refusal_is_an_answer_not_a_failure.test.tsx`), **5** (pricing). `test_the_server_serves_the_app_it_claims.py`
**6 passed**. tsc, eslint, build clean. Screenshots `live-evidence/{pricing,upgrade,landing,login,not-found}-workspace.png`.

Still open: `/2fa-setup`, `/checkout`, `/privacy`, `/mobile` (blocked by the API mount), F-41, F-37,
F-35, WP-07.

### 0.62 2026-10-17 checkpoint (fifty-second) — checkout and the second factor

Two authenticated surfaces joined the board in this pass.

**`/checkout` (F-260).** The page kept `FALLBACK_PLANS` for a failed catalogue and warned the
customer in a banner, but the card-provider read was `catch(() => {})` — a failure looked exactly
like “disabled” — and a failed crypto-rate read degraded to `0`, with the derived amount quietly
becoming `null`. The three answers are now kept as the server sent them, and `checkoutBoardConfig`
will not launder a fallback: a failed catalogue is an error carrying the banner's sentence and the
note *“the page is quoting its compiled-in fallback, not this catalogue”*; an unavailable rate is an
error, never `usd_per_coin=0`; a provider that did not answer is an error, never `enabled=false`. The
live rates endpoint currently returns **USDT only**, so the board states a two-coin gap the cards
could not say.

**`/2fa-setup` (F-261).** The enrolment state was read once and kept only as a banner. The obvious
board — one built from the setup response — would have been worse than none: `/api/2fa/setup`
returns the TOTP secret and `/api/2fa/backup-codes` returns the codes, and neither may enter the
provenance ledger. The read is now a named callback the board's control repeats in place, and the
board is built from **`/api/2fa/status` only** (`enabled`, `backup_codes_remaining`) with the note
that the secret and the codes are never part of the record.

**Proof.** `public-board-proof.mjs` **15/15** — adds C1 ink 338 `3/3 answered`, C2 **L7/9** on
`price_usd_monthly`, T1 ink 183 `1/1 answered` with no `secret` in the sentence. Tests **6** new
(`the_checkout_board_will_not_quote_a_fallback_price.test.tsx`). Full suite **4 823 · 4 796 passed ·
0 failed · 27 skipped** (rc 0). tsc, eslint, build clean. Screenshots
`live-evidence/{checkout,2fa}-workspace.png`.

Still open: `/privacy` (no honest read yet), `/mobile` (blocked by the API mount), F-41, F-37, F-35,
WP-07.

### 0.63 2026-10-17 checkpoint (fifty-third) — the board stops needing wiring

**The structural item (F-262).** Every board so far had to be built by hand: the page hoisted its
payloads and wrote a `useMemo` around a builder. Nine pages got one; the remaining routes did not,
and the reason was the plumbing rather than the idea. Two modules remove it.

`hub/spatial/lastBodies.ts` keeps the body the page **already received** — written only by the
response interceptor in `hooks/useApi.ts`, **GET only**, never `/auth/*` or payment-method paths,
at most 48 paths and 512 KB each, oldest evicted first. The provenance ledger still stores no body;
this cache never touches the network and cannot make a surface claim a payload it did not get.

`hub/spatial/liveBoard.ts` turns a list of paths into the same board every other page has:
`liveSource()` reads the held body, and when there is none it reads the **ledger** — 401/403 is
`refused`, any other failure is `error` with the ledger's own sentence, an unasked path says *“not
asked on this surface yet”*. `useLiveBoard(spec)` rebuilds when a body lands. A page now mounts a
board in six lines and makes **no second request**: the proof counts one GET per endpoint (W1).

Mounted in this pass, with no hand-written builder: `/security`, `/notifications`, `/kyc`, `/audit`,
`/leaderboard`, `/ml-ops`, `/support`, `/privacy`, `/mobile-app`.

**`/mobile` and `/mobile-app` (F-263).** `/mobile` is the mount of the mobile API v2 sub-app, pinned
by `test_the_mobile_collision_is_still_a_collision`; the page could never be served there. It is now
also routed at **`/mobile-app`** (App.tsx + `_SPA_ROUTES`), `/mobile` untouched. Mounting its board
found a defect the page had: a failed `/api/mobile/sessions` was caught into `[]` and looked exactly
like “no devices paired”. `sessionsFailed` keeps the difference and the board states it.

**`/privacy` (F-264).** The policy page holds no figures and `/api/legal/privacy` is 404, so the
honest read is the session: `useSessionAnswer()` → `/api/auth/me`, 401 ⇒ `refused`, with the note
that the policy applies to the account this browser is signed in to. The hook itself was fixed:
a dropped network used to leave `null` (an open question) forever; it now resolves to `status: 0`
and is painted as a failed read, while 401/403 remains a refusal.

**A rule the proof added (F-265).** Three of the nine descriptors named endpoints the pages do not
call (`/notifications/unread-count`, `/kyc/documents`) or a path that does not exist
(`/api/superadmin/audit` instead of `/api/admin/audit-log`). The first browser run caught them as
`0/N answered` on an authenticated page. A board may only describe a read its page makes.

**Proof.** `live-board-proof.mjs` **39/39** — nine routes, ink > 40 each, drill **L5** each, the
record's own line (`200 · 141 ms · 102 bytes`; `/audit` `200 · 102 ms · 35293 bytes`), URL unchanged
on every one, one request per endpoint, no page error. Proof log now **twenty-three scripts / 174
checks**. Tests **6** new (`the_board_opens_the_body_the_page_already_received.test.tsx`), **3**
(`the_mobile_board_separates_no_devices_from_a_failed_read.test.tsx`), **3**
(`the_privacy_page_states_whose_policy_it_is.test.tsx`). Full suite at this checkpoint: **4 846 tests · 4 819 passed · 0 failed · 27 skipped** (rc 0).

Still open: F-41, F-37, F-35, WP-07.

### 0.64 2026-10-17 checkpoint (fifty-fourth) — a door says where it goes

F-35's instrument asks one question of a departure: did the control **name its destination**? The
full census answered *no* for 220 of 226, and the first controls on most routes are the app's own
navigation — every sidebar row labelled with the page it opens. The class that marks a declared door
(`figure-door-link`) was on the figures only.

It is now on every control whose own label names where it goes: the sidebar rows and its three footer
links, the login/register/privacy links (*Create account*, *Forgot password*, *Terms*, *Privacy* …),
and the 404's primary action plus its five quick links. The 404's *Go Back* is **left undeclared** —
it does not say where it goes, and declaring it would be the lie the class exists to prevent. While
there, `/login`'s *System Status* link now points at `/system-status` rather than `/status`, which is
a `<Navigate>` alias: the click used to leave through a redirect.

**Measured.** Scoped re-run of the census on five routes: undeclared **27 → 11** (48.2 % → 28.2 %),
declared **3 → 15** (5.4 % → 38.5 %). The 404 alone: undeclared **7 → 1**, declared **0 → 6**. The
full 96-route re-run, and the per-page departures that remain, are open under F-35.

### 0.65 2026-10-17 checkpoint (fifty-fifth) — the last unreachable page

`/mobile` was the only route a user could not reach at all: the mobile API sub-app is mounted at
that prefix for its WebSocket routes, and a `Mount` registered before the SPA claims the whole
path. Both test files carried it as an exemption that "needs an owner decision".

It needed two fixes, not one. An exact `GET /mobile` route registered **ahead** of the mount frees
the bare path while leaving everything below it to the sub-app; and `StartupGateMiddleware` had to
learn that an **exact HTML route** at the requested path is a document, not an API — otherwise the
page answered `503 Server is starting up` for the whole boot window, because the `Mount` still
named the namespace.

Measured: `GET /mobile` → **200 `text/html` 9 753 B**; `GET /mobile/api/v2/quotes/XAUUSD` → **422**
missing authorization header (the API is intact). `/mobile-app` remains as an alias. Both exemption
lists are gone — `_NOT_DIRECTLY_REACHABLE` is now empty on purpose — and
`test_the_mobile_api_still_owns_its_own_paths` replaces the collision pin, so the next reader sees
both halves asserted rather than an exemption.

**Proof.** `live-board-proof.mjs` **40/40** — L9 now runs on `/mobile` (ink 331, `2/2 answered`, L5,
`200 · 68 ms · 730 bytes`, URL unchanged) and **M1** proves `/mobile-app` still serves the same page.
Proof log: twenty-four scripts / 175 checks. Full suite at this checkpoint: **4 846 tests ·
4 819 passed · 0 failed · 27 skipped** (rc 0).

### 0.66 2026-10-17 checkpoint (fifty-sixth) — the two analysis pages

`/backtest` reads three endpoints before it can draw its form — the run history, the strategy list
and the symbol universe — and `/walk-forward` reads one that currently answers **404**. Neither page
could open any of it, and the walk-forward page collapsed every failure into one sentence.

Both now mount a `useLiveBoard` board from the bodies they already received: three sources on
`/backtest`, one on `/walk-forward` claimed by **prefix** (the result id is not known when the board
is built). The 404 is a **refused** source carrying `404 · 16 ms · 78 bytes` and the server's
sentence, so "nothing has been run" and "the read failed" are no longer the same screen.

The proof's exchange check was corrected in the same pass: a refusal's exchange sentence is on the
source node itself, so `L*c` now reads the path plus its outcome rather than requiring a `GET` row to
have been opened.

**Proof.** `live-board-proof.mjs` **48/48** across **eleven** routes — `/backtest` ink 214
`3/3 answered`, drill L5; `/walk-forward` ink 121 `1/1 answered` (refused 404), drill L5,
`404 · 16 ms · 78 bytes`, URL unchanged on both. Full suite at this checkpoint: **4 846 tests ·
4 819 passed · 0 failed · 27 skipped** (rc 0).

### 0.67 2026-10-17 checkpoint (fifty-seventh) — four more operational pages

`/transparency`, `/observability`, `/tca` and `/copy-trading` each read two or three endpoints on
load and rendered the figures with no record behind them. All four now mount a `useLiveBoard` board
from the bodies they already received — the decision counts, decisions and audit trail; metrics,
services and alerts; the report, records and statistics; the leaders and the active copy sessions.

The distinction the board adds is the one the pages could not make: `/tca` and `/copy-trading`
answered with **2-byte** bodies (an empty array) on this deployment, so the screen shows zeros and an
empty list. An empty array is now visibly an empty array, a refusal is a refusal, and a failed read
is a failure with the ledger's sentence.

**Proof.** `live-board-proof.mjs` **64/64** across **fifteen** routes — `/transparency` ink 233
`3/3`, `/observability` ink 268 `3/3`, `/tca` ink 250 `3/3` (`200 · 107 ms · 2 bytes`),
`/copy-trading` ink 148 `2/2` (`200 · 399 ms · 2 bytes`); each drills to **L5**, each stays on its
route. Full suite for this checkpoint is recorded with the commit.

### 0.68 2026-10-17 checkpoint (fifty-eighth) — the console, the academy and the desk's books

Four pages that read real endpoints and offered nothing behind the numbers now mount `useLiveBoard`:
`/academy` (tutorial catalogue, and the open episode claimed by **prefix**), `/prop-firm` (challenge
status, history, breach alerts, daily statistics), `/admin` (platform overview, the last eight audit
events, alerts, maintenance state) and `/sub-accounts` (sub-accounts, teams).

Two honesty points the boards make visible: `/prop-firm` builds three of its four reads as queries
gated on the active tab, so on first paint they say *"not asked on this surface yet"* rather than
rendering as empty; and on `/admin` a **refused** alerts read is now distinct from *"no alerts"* —
the distinction the console exists to make.

**Proof.** `live-board-proof.mjs` **80/80** across **nineteen** routes — `/academy` ink 236 `2/2`,
`/prop-firm` ink 301 `3/4`, `/admin` ink 276 `4/4`, `/sub-accounts` ink 319 `2/2`
(`200 · 678 ms · 39 bytes`), each drilling to **L5** and staying on its route. Full suite for this
checkpoint is recorded with the commit.

### 0.69 2026-10-17 checkpoint (fifty-ninth) — the board every page gets without writing one

Seventy-nine of a hundred and sixteen routes had no board, and the reason was not the board: it was
the wiring. `useLiveBoard` asks a page to name its endpoints, which is right for a page that knows
them and is why thirty-three surfaces were wired by hand — and it is where the sweep stalled.

The endpoints were never missing. `useApi.ts` maps 76 api groups to their paths, and every page
names the methods it calls. `scripts/gen_page_reads.mjs` joins the two halves and writes
`src/generated/pageReads.ts` — **90 routes**, GET only, no `/auth/`, no query strings, and no path
named by more than 40 % of routes (that is the header's poll, not the page's subject). `PageReads`
mounts inside `PageShell`, on by default, with `reads={false}` on the 28 pages that already draw a
curated board.

The first attempt — everything that arrived after the page mounted — **measured as wrong** and was
discarded: on `/wallet` it drew the geopolitical ticker and the data-layer chip, shell polls named
as the page's own feeds. The derived table replaced it.

Two defects fell out of the work: `/alerts` declared `/api/alerts` while the page called
`/api/alerts/`, so the board said *"not asked yet"* about a body it held (a trailing slash is not a
different endpoint); and the table now has a regeneration test, because a generated file nobody
regenerates is worse than none.

**Proof.** `page-reads-proof.mjs` **30/30** on `/wallet`, `/portfolio`, `/orders`, `/alerts`,
`/watchlist`, `/profile`, `/correlation`: each board paints, each drills to **L5**, each record states its
exchange (`200 · 82 ms · 27 bytes` on `/profile`), no page navigated, and **P7** proves
`/security` still draws exactly one board.

**Suite.** The extra board on every page broke exactly one test and it was worth reading:
`profile_reads_the_contract_it_is_sent` asserted `getByText('7')` for the account's following
count, and the board's inspector header prints "7 records at this level" — the assertion had been
a statement about the document, not about the profile. It is now scoped to the count's own line
(`getByText(/following$/)` → `toHaveTextContent('7')`). Final: **4,825 passed · 27 skipped · 0
failed (4,852), rc 0**, 517 s.

### 0.70 2026-10-17 checkpoint (sixtieth) — the whole application, measured at once

Every depth result so far was per surface. `board-coverage-sweep.mjs` asks the application instead:
it signs in as superadmin, opens every route in `pageReads.ts` plus every curated route, and
records whether a board mounted, whether it painted, how many sources answered, and whether the
route stayed put.

**91 routes · 89 show a board · 80 with at least one answered source · 86 declare reads and none of
them is blind · 0 routes left their own URL.** (The first run said 98 routes and 93 declaring reads;
seven of those keys are `:id` shapes, each of which opened the 404 page — whose board then counted
as the route's. The sweep now names them as shapes and does not open them.)

The first run of the sweep was wrong and had to be fixed before it could be believed: it identified
a board by `data-testid$='-workspace'`, so it missed the dashboard's desk (named `Desk — …`) and
every route whose lazy chunk mounted after its seven-second poll, and reported eight "blind" routes
of which six were false. It now looks for the accessible name every board carries
(`… — spatial record view`), waits twelve seconds, and settles before reading ink.

The two genuine gaps it found were pages that never used `PageShell` — `/terminal` and
`/onboarding` — so the shell-mounted board could not reach them. Both now mount `PageReads` in their
own layouts. The two routes still without a board declare nothing to draw: `/settings` (its sections
are tab-lazy) and `/analytics` (it renders the Hub console, which draws its own scene).

### 0.71 2026-10-17 checkpoint (sixty-first) — the assistant that is actually on the page

The owner's inventory (`docs/ai/AI_HUB_CAPABILITY_INVENTORY_2026-10-17.md`) recorded the
cross-page presence as *Partial*: procedural head instead of the approved PNG, `micOpen` hardcoded
`false`, and an "Ask about this page" control that opened a list and sent nothing. All three were
true, and a fourth was true beside them — the dock was **unreachable** on a normal page, because it
stays down unless speaking, listening or alerting and nothing outside `AIChat` ever called it.

**What it does now.** The approved Library artwork, unchanged. The microphone's real state travels
on `hub/micBus.ts` from `useVoice` to the head. `hub/PresenceAsk.tsx` sends one turn through
`POST /api/chat` — the same client, policy and provider chain as the chat page — with this page as
`hub_context`, cancellable, with the reply's provider named and an offline answer labelled as
reference. It is called by **⌘/Ctrl+J** and by the command palette's *Ask the assistant about this
page*; focus lands on the question field.

One defect was found by measuring rather than reasoning: the first version dispatched a window
event to open the panel, and the dock — which mounts a render *after* the shortcut — never heard
it. The ask is a counter (`askSequence`) now; the browser proof reads 5/5.

**Environment note, learned the hard way.** The browser proofs need a local Redis: with the
revocation store down, `/api/auth/me` answers **503**, the refresh attempt answers 503 and then
401, and the client correctly signs the session out — so every proof run after a sandbox reset
lands on `/login`. Start it from the venv's `redislite` binary with the password in `.env`
(local-only, untracked); the recipe is in §0.8.

**Passing at this checkpoint:** `presence-dock-proof` **5/5**, `page-reads-proof` **30/30**,
`live-board-proof` **80/80**, board-coverage sweep **91 routes · 89 boards · 80 answered · 86
declare reads · 0 blind · 0 navigated**. Frontend suite: **324 files passed · 3 skipped (327);
4,840 passed · 27 skipped · 0 failed (4,867), rc 0**, 764 s.

### 0.72 2026-10-17 checkpoint (sixty-second) — the doors that did not say where they went

The owner's sentence was structural: *"the drill-down failed for a structural reason — fix it,
and everything else that blocks advancing."* The census built for F-35 ran across the whole
application on the post-repair bundle: **94 routes · 354 clicks**. The previous whole-application
reading was 551 clicks with a looser rule; this one applies the finalised standard and the real
destination of every click.

**What it found.** Sixteen doors did not say where they went. Two of them were worse than silent
— `/security` and `/auto-heal` both offered *Dashboard* and navigated to the **public landing
page**: the label was right and the destination was wrong. Two metrics answered by leaving the
page (`/bot` *Trades recorded* and `/tca` *View P&L Impact*, both to `/pnl`) although the records
were already in memory. The rest were action labels on navigation — *Upgrade*, *View Plans*,
*Sign in*, *Back to sign in*, *Request new link*, *Home*, *All Plans*, *Skip* — a duplicate chip
(*Nuclear Risk* pointing where *Geopolitical* pointed), and two logos whose announced name was
only the product name.

**What the pages do now.** `MetricTile` can act in place: a button with `aria-expanded` and
`aria-controls`. `/bot` opens `TradeDrill` — the trade, its fill facts, and the broker order that
carried it, or an explicit refusal when the order feed no longer holds it. `/tca` opens
`PnlImpactDrill` — the signed sum of `slippage_usd`, drilled total → broker → symbol → the
individual fill, with a loading state so a slow read cannot look like a zero. Both read the
payload already on the page; neither fetches. Every other door now names the page it opens, and
where the destination is role-dependent (Onboarding's skip) the label is computed from the same
variable the click uses. `/security` and `/auto-heal` go to `/dashboard`.

**Two instrument corrections.** The probe preferred `innerText` over `aria-label`, so a brand or
icon door's declared name was invisible to the audit; it now reads the announced name. And the
app root had no words, so a logo that says "home" could never declare it; the scorer now accepts
`/` when the label names home or landing. Both live in the scripts.

**Measured after the repair.** The 13-route repair census read **1 undeclared of 48 (2.1 %)** —
`/checkout`'s *← Pricing & plans* pointing at `/upgrade`; it was repointed to `/pricing` (the same
catalogue component). The full post-repair census reads **1 of 354 (0.3 %)**; that one is the 404
page's history-back *Go Back*, which cannot name a destination by construction and has been
replaced by a *Dashboard* destination, re-measured **0 of 4**. Dead controls fell from 41.2 % to
14.4 %; the largest remaining group is the external GitHub documentation links on `/docs`, which
the probe cannot follow. `the_page_answers_in_place` proves the two conversions **4/4**,
including the assertion that would fail if the tile were still a `<Link>`.

**Passing at this checkpoint:** frontend suite **326 files passed · 3 skipped (329); 4,847
passed · 27 skipped · 0 failed (4,874) · rc 0**, 691 s. `npx tsc --noEmit` rc 0 and `eslint`
rc 0 on every file touched. The hub's §27 guard is green again: `PresenceAsk` no longer opens a
second polite live region — the answer takes focus when the turn settles, which the dock proof
asserts instead of the attribute it used to carry.

### 0.73 2026-10-17 checkpoint (sixty-third) — the three doors that could not be relabelled

F-35 closed by making every remaining departure *say* where it went. Three controls could not be
fixed that way, because no label makes their destination reachable or their action real:

* **`/docs`** was a directory of doors out of the application — every guide a GitHub `blob` URL in
  a new tab, and three of the eight cards were nothing else. The markdown was never missing. A new
  read-only route pair, `GET /api/docs` and `GET /api/docs/{slug}` (`api/docs_library.py`),
  publishes the 74 files in `docs/`, and `DocsPage` grew a reader that renders the document **in a
  panel on the page**. Refusals are the point: traversal, an absolute path, a non-markdown name and
  an unknown name are **one indistinguishable 404**; working notes are hidden; a file over 512 KiB
  is refused with its size instead of truncated. The renderer never injects HTML.
* **`/wallet`'s "+ Add Payment Method"** pointed at `/settings?tab=billing`, and before an earlier
  repair at `/checkout` (a *plan purchase*). It is now a panel on the wallet that asks
  `/billing/stripe/config` and prints whichever answer is true, then attaches a `pm_…` token
  through the endpoint the app already serves. This build loads no third-party script —
  production's CSP is `script-src 'self'` — so the panel says card entry happens in the provider's
  tokeniser rather than pretending to host a card form.
* **The support launcher** opened on `pointerup` only, so it was dead for every keyboard user;
  `onClick` now opens it, with a 400 ms double-fire guard so a mouse click opens once and a drag
  still does not open the panel.

**Also in this checkpoint.** The size and colour ratchets were blocking the commit for reasons
inherited from earlier waves, so both were driven properly rather than adopted: 65 inline
`fontSize` literals across 16 files became the role tokens `--fs-*` they already equalled at the
default tier, `gap-2`/`gap-0` became `gap-s3` / nothing, `MetricTile`'s last two literals became
`gap-tight` and it left the debt record entirely (a *shrink*, banked with `--adopt`), and the two
colour literals became `resolvePaint`/`tokenColor` — `SpatialScene`'s private resolver with its own
`#8a8f98` fallback was a second seam for a value `lib/tokenColor.ts` already owns.

**Measured at this checkpoint.** `/docs`+`/wallet`+`/onboarding`+`/tca` census: **1 undeclared of
25**; after naming the TCA door (*Start Trading* → *Open Trade*) and repairing the support
launcher, `/tca` alone is **0 undeclared of 8, 0 dead**. Browser `wallet-and-docs-proof.mjs`
**7/7**. Unit: docs library **15/15**, docs reader **4/4**, wallet panel **4/4**, support launcher
**25/25**, docs generation test now current (`gen:reads` → **94 routes**). Ratchets: sizes
**1224 (baseline 1224)**, colours **425 (baseline 425)**.

### 0.74 2026-10-17 checkpoint (sixty-fourth) — the instrument, the gate, and four pages that now open

**A numbering correction, first.** The commit that landed the census rule (`67bf1bbba`) was
labelled **F-286** in its message. The register had reached **F-276**, so that label pointed at
six findings nobody had written. The rows below are **F-277…F-283**; the commit message's number is
superseded by this section and by the register. History is not rewritten to hide it.

**The instrument was answering part of the question.** The census asks, per click, whether
something changed on the page. It read text, row counts, dialog counts, canvas counts, `aria-*`
state — and not **field values**, because a `<textarea>`'s value is not text. The four
example-prompt buttons on `/ai-strategy`, each of which fills the prompt box, therefore measured
as four dead controls. `fields_sig` now snapshots user-editable values (`input`, `textarea`,
`select`; never `hidden`, never `password`) and `score-drilldown.py` counts a changed value as an
answer. The same pass gives the census a **committed artifact**: `compact-drilldown.py` writes one
row per route plus the whole list of undeclared departures and dead controls, so the two traces are
committed at 40 KB and 12 KB instead of living only in `/tmp`.

**F-35's baseline was misquoted by its own finding.** The row said “59 undeclared (39.1 %), 0
declared”. Scored by the finalised rule the same artifact reads **17 undeclared, 42 declared by
name, 60 in place, 32 dead** — 59 was every departure, and the split is the finding. The sentence
now says that, and says the earlier reading is superseded.

**The order page now names the gate.** `/orders/:id` had the fill and not the decision.
`GET /trading/orders/{id}/risk-decision` is now read and rendered as three different answers:
the decision (outcome, refusing gate, every gate with its reason, inputs hash, time), `recorded:
false` with the ledger's own reason **and its `not_a_claim`**, and a failed read stated as a failed
read. The distinction is the point: collapsing them would be a false statement about risk control
on the page where it matters most. `/orders` also stamps every read (`read 3 · last at 22:41:07`).

**Four pages that had nothing to open.** `/trade`, `/orders/:id`, `/positions/:id` and `/alerts/:id`
carried no spatial record view while seventeen workspaces did. Each now composes a
`PayloadWorkspace` over the reads it already made — the desk from account · positions · trades,
the order detail from the order and its decision, the position detail from the open-position read
that resolved it, the alert detail from the alert and its trigger history. No new request, no
change to any order path: `autoScene` is the depth, and the pages supply the payloads.

**Two more controls that did nothing visible.** `/performance` Refresh now stamps its read the way
`/orders` does; `/journal` Export CSV reports `Exported CSV · N KB at HH:MM:SS`, which is also the
only confirmation a blocked download would lack; `/leaderboard`'s “Start Trading” now says
“— opens the Trade page”.

**Measured at this checkpoint.** `the_alerts_page_names_every_control` **3/3**;
`the_order_page_names_the_gate_that_decided_it` **3/3**; `the_docs_library_reads_without_leaving`
**16/16**; `the_drilldown_census_answers_what_it_asks` **8/8**; the record-page suite **7/7**;
positions+portfolio **16/16**; order book **15/15**; performance **19/19**. tsc and eslint clean on
every touched page. Ratchets unchanged: sizes **1222/95**, colours **424/73**. The post-repair
whole-app census (94 routes, in flight at this checkpoint) is F-35's next measurement.

### 0.75 2026-10-18 checkpoint (sixty-fifth) — every door names its page, and the record pages are proven

**The eight-route door census is clean.** F-35's remaining undeclared departures were
concentrated on the routes a stranger sees first. Each was measured on the running build, repaired,
rebuilt, and re-measured: **0 undeclared of 57 clicks**, 19 declared by name, was 10 undeclared of
57. The fixes are the label and one false claim:

* the three landing CTAs and the catalogue-driven plan CTAs now say `— opens the register page`;
  the word matters, because the scorer declares a door only when the destination's own segment
  appears in the name ("registration" is not "register";
* `/mobile`'s `Security` is `Settings — Security`, `/admin`'s `View all →` is
  `View all — opens the Audit Log`;
* and `/pricing` no longer calls the free tier "Current plan" to someone who is not signed in —
  `normalisePlan(undefined)` is `'free'`, which made a stranger's first screen assert a plan they
  never chose, behind a button that left the page. `isActive` now requires a session.

**The record pages are proven in a browser, not only in tests.** `record-pages-open-in-place-proof.mjs`
runs eight checks on the running build and passes **8/8 with 1 skip**:

* T1/T2/T3 — `/trade`'s desk board is painted (ink 311, 2/3 sources answered); Account → equity
  shows the payload's own `100000` and the floor states why the walk ends; the same board walks
  **six levels** (Account → `GET /api/trading/account` → Response → body as received → equity);
* O1/P1 — `/orders` and `/performance` stamp every read, and a second press changes the stamp
  (`read 1 · last at 02:32:45` → `read 2 · last at 02:32:46`) instead of appearing inert;
* J1 — `/journal`'s Export CSV says what it wrote (`Exported CSV · 1 KB at 02:32:55`);
* A1/A2 — a **self-cleaning fixture** alert created through `/api/alerts/` (with the CSRF cookie
  echoed as the app's own client does), drilled `Alert → conditions → 0 → threshold` to **L5/8**
  showing the payload's `2500`, then deleted again (`DELETE → 200`);
* D1 skips by design: no order exists on this account and the proof will not place one, so the
  order page and its gate panel are covered by `the_order_page_names_the_gate_that_decided_it`
  (3/3) instead.

`/trade`'s board had been naming `/api/account`; the page reads `/api/trading/account`. That is
F-265's rule (a board may only name an endpoint the page actually asks) broken by the page that
introduced five-level depth, which is exactly what the browser proof is for.

**Measured at this checkpoint.** Door census 8 routes · 57 clicks · 0 undeclared · 19 declared ·
30 in place · 8 dead; the 94-route census of the repaired build remains 14 undeclared · 99 dead
(68 of them had asked the server). Unit: drilldown census **8/8**, docs library **24/24**,
landing/pricing **79 + 23**, alerts naming **3/3**, order gate **3/3**, record pages **7/7**,
order book **15/15**, performance **19/19**, positions+portfolio **16/16**. tsc and eslint clean;
`npm run build` rc=0. Ratchets: sizes **1222/95**, colours **424/73**.

### 0.76 2026-10-18 checkpoint (sixty-sixth) — the census stops inventing dead controls, and the last dead controls answer

**The instrument had three blind spots; all three were in it, not in the pages.** F-35's successors
were found by reading the repair's own numbers, and each one had been mislabelling a real control:

* a `target=_blank` link never changes `page.url()`, so the three external app links on `/2fa-setup`
  were recorded as in-place answers. The probe now reads `target` and the **absolute** href from the
  element it actually clicks, and the scorer treats such a link as a departure — declared only when
  the name says it opens something ("— opens Google Play in a new tab");
* four `/kyc` pickers all announced "Choose file…", and **all four clicks resolved back to the
  first button**, so three controls were never measured. Controls now carry a stable ordinal among
  same-named siblings, and the probe clicks the ordinal it enumerated;
* an **already-selected** chip (`Monthly`, `All`, `INFO`, the current breadcrumb) cannot change the
  page by being pressed again. It is now recorded and scored as `already_in_state`, its own column,
  so `dead` still means "a control that could have acted and did not". The fix on the pages is the
  same fact stated properly: every one of those toggles now carries `aria-pressed`, and the current
  breadcrumb carries `aria-current="page"`.

**The product repairs that closed the rest of the dead list.** The scene on `/orders` and `/kyc` did
not open its record — `PayloadWorkspace` handed the selection to `DrilldownInspector` as a mount
seed only, never as `focusPath`, so a node click changed a highlight and nothing else. `/orders`
"Apply filters" and "Clear filters" now print what was applied and that the list was re-read. Both
Refresh buttons (`/mobile`, `/admin`) stamp `read N · last at HH:MM:SS`; the image picker,
microphone and five document pickers say that the picker/OS was opened and that nothing is uploaded
or sent until a file is chosen; the five KYC pickers are named per document. The billing cycle,
billing range, tenant filter, broadcast type and leaderboard range announce their state.

**Measured on the rebuilt app (`drilldown-repaired-2026-10-18.compact.json`):** 10 routes · 76
clicks · **0 undeclared (0.0 %)** · **0 dead (0.0 %)** · 6 already-in-state · 19 declared doors · 51
in place. Contrast with the 94-route census of the repaired build: 14 undeclared, 99 dead (68 had
asked the server). `/kyc` and `/orders` score **0 dead of 19 clicks**; `/admin` 0 of 6.

**The record pages are still proven in a browser.** `record-pages-open-in-place-proof.mjs` passes
**8/8 with 1 skip** on this build: T1 ink 314 with 2/3 sources answered; T2 Account → equity shows
the payload's `100000` and the floor's reason at L3/6; T3 walks six levels (Account →
`GET /api/trading/account` → Response → body as received → equity); O1 `read 1 → read 2`;
P1 `not re-read yet → read 1`; J1 `Exported CSV · 1 KB at HH:MM:SS`; A1 drills `Alert → conditions →
0 → threshold` to L5/8 showing `2500`; A2 removes the fixture (`DELETE → 200`); D1 skips by design
(no order; the gate panel is unit-covered 3/3).

**Tests.** Drill-down census unit **13/13** (three new cases: a `_blank` link is a departure, an
unnamed new-tab link is undeclared, an already-pressed chip is not dead). Targeted frontend batch
touching every changed page: **186 passed across 10 files**. tsc and eslint clean; `npm run build`
rc=0. Ratchets: sizes **1222/95**, colours **424/73**; correction register regenerated — 105
findings · OPEN 2 · PARTIAL 6 · FIXED 92.

### 0.77 2026-10-18 checkpoint (sixty-seventh) — three hubs became workspaces, and the API surface has a census

**F-41 is re-measured on today's build, with the same instrument and the same 96 routes.** The page
audit's floors were last read on 2026-10-12, before the board programme:

| Floor | 2026-10-12 | 2026-10-18 |
|---|---|---|
| F1 no live data surface | 26 | **5** |
| F2 fewer than 2 headings | 8 | **5** |
| F3 fewer than 3 in-page controls | 27 | **1** |
| F5 no state marker captured | 62 | **11** |
| **score ≤2 of 4** | **37** | **4** |

81 of 96 routes now score 4/4 (was 17). The four pages still at ≤2/4 are the by-nature set —
`/forgot-password`, `/reset-password`, `/terms`, `/risk-disclosure` — and the remaining F1/F2/F3
misses are the auth forms, the legal pages, the 404 and `/ai-assistant`, whose live content is the
transcript. That set is now named with a reason, the way F-79 names its headless webhooks, instead of
being silently excluded.

**The last index-shaped pages were three hubs.** `/ai`, `/community` and `/account` rendered
`<Hub />` — a grid of described cards and *one* button, which is the "where to next" shape the owner
rejected and F-41 measured (F3 = 1, no live surface). Each now carries the same board every
operational page carries, built from the reads its own children make:

* `/ai` — `/api/brain/status`, `/api/ai/signals`;
* `/community` — `/api/leaderboard`, `/api/copy-trading/status`;
* `/account` — `/api/profiles/me`, `/api/auth/sessions`, `/api/2fa/status`, `/api/billing/subscription`.

The cards stay below (Directive C). In isolation all three score **4/4**, and the drill census over
them reads **0 dead, 0 undeclared of 15 clicks**. `/ai-chart` also gained the panel heading its chart
never had — its only heading had been the footer's "where to next".

**The board now says which state it is in.** The header printed `2/3 answered` and nothing else, so
the page audit could not see a state marker even when one of the reads had failed. It now reads
`2/3 answered · 1 refused · 1 not read yet`, or `all answered`, and the probe's vocabulary was
extended to the words the component actually uses — the sentence is the component's, not written for
the probe. Eleven routes still miss F5; they use the older single-purpose workspaces
(`/dashboard`, `/home`, `/analytics`, `/operations`, `/ai-chart`, `/ai-charts`, `/settings`), which
do not yet state their read state. That is the remaining item in F-41.

**The API surface now has a census of its own** (F-36, F-79). `audit-2026-10/api-callers.py` joins the
live `/openapi.json` against every request call in `frontend/src`:

* **1 274 operations** over 1 153 paths; **831 called (65.2 %)**, 4 mention-only, **439 silent**
  (34.5 % — down from the 43 % F-36 records);
* **544 write operations**, 361 called, **179 silent**.

The older write-only instrument was re-run too: **527 write routes, 371 called, 10 mention-only,
4 headless by rule, 142 unreferenced anywhere** — against the 177 F-79 recorded. Its self-test still
resolves a known-referenced route and still refuses a fabricated path. Neither finding closes: a
third of the documented surface still has no screen.

**Tests.** API-caller matcher **6/6** (`test_the_api_caller_census_joins_both_sides.py`); drill-down
census **13/13**; full frontend suite **330 files / 4 863 passed / 27 skipped**; `npm run build` rc=0;
tsc and eslint clean. Python suites need the environment loaded (`set -a; . .env; set +a`) — without
it `SECURITY_JWT_SECRET` is unset and four GraphQL token tests fail for that reason alone, not on
code.

**Artifacts refreshed:** `anatomy/superadmin.json` (96 routes), `depth/per-page.tsv`,
`depth/SUMMARY.md`, `api/callers-2026-10-18.json`, `source/write-route-reachability.json`.

### 0.78 2026-10-18 checkpoint (sixty-eighth) — the workspaces say what they read, and the page audit's last floors close

**The seven pages the page audit still scored as having no state marker now say it.** The analytics and
operations consoles print `read n/3 sources · all answered` (or `· 1 failed`, `· not read yet`); the
settings strip appends `all answered` or the count still unread; the dashboard's feed badge adds
`feed answered` / `no tick yet` beside the socket state; the chart's stream bar says `all streams
answered` or that the stream failed. None of these sentences was written for the probe — the probe's
vocabulary was extended to the words the components already use.

**F-41, final measurement of this batch** (same instrument, same 96 routes, 12 s settle, 0 failed
captures):

| Floor | 2026-10-12 | 2026-10-18 |
|---|---|---|
| F1 no live data surface | 26 | **5** |
| F2 fewer than 2 headings | 8 | **5** |
| F3 fewer than 3 in-page controls | 27 | **1** |
| F5 no state marker captured | 62 | **4** |
| **score ≤2 of 4** | **37** | **4** |

Distribution: **4/4 = 88**, 3/4 = 4, 2/4 = 2, 1/4 = 1, 0/4 = 1. The four at ≤2/4 are
`/forgot-password` (1), `/reset-password` (0), `/terms` (2) and `/risk-disclosure` (2) — the
by-nature set now named with its reason, alongside `/login`, `/register`, `/this-page-does-not-exist`
and `/ai-assistant` at 3/4.

**Why F1 still fails on five.** `/ai-assistant`'s live content is the transcript; the two legal
documents have no data by nature; `/forgot-password` and `/reset-password` are one-purpose forms, and
the reset page with no token is *correctly* showing "Invalid reset link" with no controls. Padding any
of them with a table to satisfy a mechanical floor would be the rubric writing the product; the
finding now states the exemption and its reason instead.

**Tests at this checkpoint.** Analytics/operations/settings/dashboard suites re-run where the copy
changed; `integration.test.tsx` **22/22** (the WS badge still reads `Live`/`Stalled` exactly, the new
sentence is a sibling). tsc, eslint and `npm run build` clean; ratchets at baseline (1222 / 424).
