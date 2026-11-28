# PRESENCE agent work queue, 2026-11-27

Status: a dated working record (tier T3), updated in the same commit as each item so the remote tip is always true.
Scope: the mock-data presence world prototype in `docs/ai/prototypes/presence-world/`. It is a design prototype, not a
feature: nothing in it is wired to trading, orders, risk limits or a real route. A PLATFORM agent works in parallel on
the platform decisions and pushes to the same branch (`claude/brave-hamilton-f9ih9s`); this queue is the PRESENCE half.

PRIVATE REVIEW ONLY: the built page embeds Mixamo-derived models (Michelle, Xbot) and the owner's picture. The repo is
private; do not publish or share the page outside private review.

Owner decisions applied (2026-11-27, `docs/ai/research/2026-11-27/OWNER_DECISION_LIST.md`):

* T0-06 = B: camera evidence retention is short, 7 days (planning default until counsel and the privacy impact
  assessment confirm), owner-only, audited, consent until revoked with a revoke button. The PLATFORM agent writes the
  design; the BUILD of any camera storage is gated on the privacy impact assessment. This agent writes no storage.
* T0-09 = A: the owner confirmed in writing that the first published artifact link with the Mixamo-derived models is
  private. The repo cannot verify it.
* T1-02: the pinned owner account is `Hopefx` (UNVERIFIED that it exists as stated).
* Directive 23 (incident view) and directive 15 (limits are changed by a person on the Risk page; the AI never proposes
  a tighter limit) stand. The 3D world lives inside AI Core, superadmin only (`PRESENCE_ROLE`,
  `api/ai_presence_signals.py`). ADR 0061 (rigged 3D character) is STILL an owner decision and is not decided here.
* LATER 2026-11-27 (second batch, directives 44, 49, 50, 51): ADR 0061 decided as option A (the rigged character
  replaces the head; fallback the built-in 3D figure; no-WebGL text status), BLOCKED on a licensed asset; the 3D world
  replaces the AI Core presence page and the flow prototype is approved (port may start test-first); everything shown
  must be real (plugin agents, leases and proposals stay hidden, not mocked); the owner retires the old published link.

Resume rule: after a usage cut, read this file from the remote tip and continue from the first item that is not DONE.

| # | Item | Status | Commit | Evidence | UNVERIFIED |
|---|---|---|---|---|---|
| 1 | Queue file and decisions applied to `REMAINING.md` | DONE | `837c6c193` (pushed) | `REMAINING.md` rows C-5, D-1, D-2, D-4, D-7, F-2 changed; count of rows needing an owner decision 32 to 27; 81 rows unchanged | Whether the named account exists; whether the link is private; the 7 days is a planning default, not a legal conclusion |
| 2 | Remove the mock camera tiles from the incident view | DONE | `9dbea76f5` (pushed) | `source/proto/proto.script.js`, `m29b_incident.js`, `proto.src.html` edited; `tm29b.cjs` rewritten; run in a scratch build (headless Chromium, software GL): 14 of 14 checks pass in full and reduced motion, 0 page errors, 0 getUserMedia calls; screenshot inspected; `REMAINING.md` D-3, D-4, A-10 and README updated | Real-GPU behaviour; the built page in `built/` still has the tiles until item 7 |
| 3 | Driver assertions, DRIVERS.md index and a JS runner | DONE with open failures (measured, not clean) | `0adbe1407` (pushed) | Measured 2026-11-27 in three passes: 30 assert entries PASS, 13 fail or unclean, 6 time out, exploratory 10 RAN / 8 CRASHED (load). Harness fixed (`pw_defaults.cjs`) and test defects fixed in 9 drivers without touching an assertion; 4 assertion failures (tm20, tm27, tm28, tm29) unexplained, prototype not changed | No single clean run; failed rows not re-run after the fixes are UNVERIFIED; real GPU never |
| 4 | Wiring adapter (prototype level, JS) and tests | DONE | `f1c3cdfb3` (pushed) | `presence_adapter.js` + `test_adapter.cjs`: 22 of 22 checks pass (node, no browser); fixtures are real route output (signals empty and one refusal, vision, risk measured and absent, one amber notice, chat status in the sandbox default); REMAINING B-1, B-2, A-4 updated; no live backend called | Model-ready chat status and the measured learning_loop shape were not captured; staleness ttl values are an adapter choice; agents, attacks, geopolitical, geospatial, devices are not bound (marked MOCK) |
| 5 | `MOCK_TO_REAL.md` data-source map | DONE | `e5d219c73` (pushed) | 25 mock values mapped to real routes or modules with file:line read on the tip; gaps named (geo enrichment, roster, leases, approver binding); correction found: the shipped presence already reads a measured market symbol from `/api/ai-core/presence` (REMAINING A-4 amended); geo lookup exists in `security/global_fortress.py:286` using an external service | Routes read, not executed (except the three with fixtures); whether `/api/security/attacks` returns geo; news router auth; consent store durability |
| 6 | `PORT_PLAN.md` (documentation only) | DONE | `cf4ca6f6b` (pushed) | Existing presence code read (hub/, lib/presenceLayout.ts, presenceSignals.ts, panelField.ts, tests, ratchets); 11-row what-exists table and a 10-step test-first breakdown; React port NOT started; found hub/AGENTS.md: the owner-approved head artwork must not be replaced by a procedural head, which conflicts with the 3D prototype unless the owner decides | Nothing run; mount (C-3) undecided |
| 7 | Rebuild and store the page once | DONE | commit subject "presence queue 7/8" | Rebuilt from current repo sources in a scratch copy (build.py d= repointed, scratchpad untouched): 10,148,370 bytes, sha256 `e8a5b386...`; opens headless with 0 page errors and 0 console errors, 40 frames, removed risk-limit phrases 0, camera tiles 0, empty state present; stored as 12 split gzip parts under 500 KB in `built/rebuild-2026-11-27-camera-removed/` with SHA256SUMS and README; round trip sha256 equal, so the superseded parts and SHA256SUMS were removed | Real GPU; the full driver suite against this exact file; the published artifact link is not retired (owner) |
| 8 | Close-out | DONE | commit subject "presence queue 8/8" | docs_registry clean, docs_freshness 0 blocking, doc_metrics 0 drifted, gate_evidence 45/45 proven, correction_register 200 findings (OPEN 16, PARTIAL 2, OWNER 3, UNVERIFIED 2, FIXED 177) document agrees; ruff 383 errors and 245 unformatted files (both equal to baseline); REMAINING.md 81 rows, 27 need an owner decision; item 7 follow-up skipped (prototype source unchanged since d947b35eb) | Worktree removal only after the remote tip is confirmed to hold every commit |
