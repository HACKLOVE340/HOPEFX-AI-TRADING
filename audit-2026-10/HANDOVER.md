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
