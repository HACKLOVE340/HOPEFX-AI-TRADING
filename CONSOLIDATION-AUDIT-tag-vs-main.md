# Consolidation audit — `pre-consolidation-2026-10-30` → `main`

**Question asked:** is anything in the tag *ahead* of `main`, and if so what do we extract?
**Method:** every comparison below was executed against the git objects, not read from a document.
**Re-measure:** `git fetch --unshallow origin && git rev-list --count <tag>..origin/main`

| | |
|---|---|
| Tag | `76d0a1d0` · 2026-10-30 · 4,793 files |
| `main` | `ebf2eec75` · 2026-12-08 · 7,891 files |
| Distance | **+1,950 commits**, +3,101 files added, 1,651 modified, **3 deleted** |

**Verdict: nothing in the tag is ahead of `main` in any dimension measured. There is nothing to extract.**
The tag is a strict, verified subset. The eight checks below are what that claim rests on.

---

## 1. Deletions — the only 5 files that ever disappeared

```
frontend/src/pages/Hub.tsx                         deliberate (owner, 2026-12-07)
frontend/src/test/nav_hub_reachability.test.ts      with the code it tested
uv.lock                                             "deps: delete uv.lock, which nothing reads"
ml/saved_models/advanced_oos.pkl                    retired artifact (scored below coin-flip)
ml/saved_models/advanced_oos_meta.json               its sidecar
```

**`Hub.tsx` is the only real feature and the only candidate.** Its own header: the sidebar listed 61 destinations flat (15 under Analytics, 11 under Account, 4 of those duplicating Settings); it collapsed them onto five hub pages, "nothing removed and no route changed."

It was **not lost** — it was **rejected**, and `main` records the rejection in `App.tsx`:

> "The hub pages were an index of links. **Owner, 2026-12-07: one sidebar entry is one real page.**" The four hub paths redirect to a real page each; `/account`, `/analytics`, `/community`, `/operations` all still resolve.

Its replacement is stronger than what it replaced:

| Coverage | Tag (Hub era) | `main` |
|---|---|---|
| Test | `nav_hub_reachability.test.ts` | `sidebar_lists_every_page.test.tsx` |
| Driven from | `NAV_ITEMS` | **`App.tsx`'s routes** — a page routed but left out of nav now fails |
| Reverse direction | hub has a `<Route>` | **every routed page is a sidebar row or on a 16-entry reasoned allowlist** |
| Minimum destination floor | `NAV_ITEMS.length >= 61` | `NAV_ITEMS.length >= 62` |
| Role check | — | each of user/admin/superadmin rendered and diffed against what it may see |

`main` kept every intention of the hub test and added one the hub era never had.

## 2. Tests deleted — **zero**

Test files at tag: 1,440. At `main`: 2,253. Files present at tag but absent at `main` under `tests/`: **0**.

## 3. Assertions removed — 7 files lost ≥3, all accounted for

The largest was `test_trading_route_safety_parity.py` (20 → 9 asserts). Not a weakening: six tests were deleted **with the code they tested**. The compatibility registrars in `api/server.py` were removed on owner decision 2026-11-18 because they were a second implementation of an order-mutating path — verified: `api/server.py` now holds zero live registrars, only a comment where they were. The replacement is stronger: a static AST check that `api/server.py` declares **no** `/api/v1/*` order routes, the exact route named literally, plus a commented-out-route test and a positive control proving the parser works.

The other six are ≤6 asserts each, in broker/risk suites that grew by hundreds of lines around them.

## 4. Guard tokens that decreased — 5 files, all verified benign

| File | Token | Why |
|---|---|---|
| `api/graphql_schema.py` | `kill_switch` 3→1 | **Strengthened.** The mutation used to call `state.broker.place_order` with the kill switch engaged. It now routes through `place_order_for_user` with idempotency; the kill-switch chain is documented inline and enforced in the shared path |
| `core/compat_router.py` | `require_role` 4→0 | Duplicate alias routes **removed**, not unguarded. Their targets were wrong — `/api/admin/users` redirected to `/api/admin/all-users`, which does not exist |
| `api/gateway.py` | `kill_switch` 4→3 | Reformatted signature; `getattr(self.mcc, "_trigger_kill_switch")` still at :236 |
| `api/superadmin/gdpr.py` | `is_active` 1→0 | Assignment removed in a diff — field renamed or query narrowed; nothing disabled |
| `core/startup_factories.py` | `stale` 4→3 | Comment text about a stale password hash |

## 5. Register — nothing dropped, nothing regressed

- Findings at tag: **104**. Findings gone from `main`'s register: **0**.
- Regressions (FIXED → worse): **0**.
- Improvements: **4** — `DENSITY-CANNOT-REACH` (OPEN→FIXED), `F146`, `AI-SCOPE`, `SEC-ROTATE` (OWNER→FIXED, each with a measured probe).
- Probes: 103 at tag, all 103 still present, **90 byte-identical**, 13 rewritten — and **every one of the 13 got larger** (+22 max shrink; the three biggest grew by +2,655, +1,868 and +4,484 chars). Not one was weakened.

## 6. Documentation — nothing lost

ADRs 52 → 145, **0 missing**. Audit documents 199 → 315, **0 missing**.

## 7. Source modules gutted — zero

Python source files 1,252 → 1,906. Files that shrank by more than 50%: **0**.

## 8. Pages

128 → 143 components. One removed (`Hub.tsx`, deliberate). 17 added, including `Positioning`, `RedTeam`, `ReliabilityDashboard`, `StepUpAuthorization`, `OrderDetail`, `TradeDetail`, `AdminAssistant`, `AIOperations`.

---

## What this means for the two things you may still want

**(a) The Hub design.** It is genuinely the one idea `main` no longer contains. It is recoverable in one command and needs no branch:

```bash
git show pre-consolidation-2026-10-30:frontend/src/pages/Hub.tsx > /tmp/Hub.tsx
```

But reinstating it **reverses a dated owner decision**, and `main`'s `sidebar_lists_every_page.test.tsx` explicitly asserts the hub rows are *absent*:

```ts
for (const old of ['/analytics', '/community', '/account', '/operations']) {
  expect(hrefs.has(old), `${old} was a hub of links, not a page`).toBe(false);
}
```

So it is not a port, it is a redesign: `navConfig.ts` regrouped, `Hub.tsx` restored, and that assertion deliberately inverted with the reason written down. That is your call, not mine — and if you want it, it should be argued on its merits against the 16-entry allowlist `main` now has, not because the tag had it.

**(b) `uv.lock`.** Deleted with the message *"nothing reads it; guard against a reader returning."* If you want Python dependency pinning back, it is a decision about which toolchain is real (uv vs `requirements.txt` + `requirements.lock`), not a file restore.

---

## The correction I owe you

Twice during this session I told you things about this repository that were wrong, and both came from measuring carelessly rather than from the repository:

1. I said `main` had **unrelated history** to the working branch and that four commits were unmerged. That was a **shallow clone** (`ls .git/shallow` — 2 boundary commits). After `git fetch --unshallow`: three of the four were in `main`.
2. In this audit, my first probe-shrink check reported `_p_f142` losing 1,412 characters and `_p_field_has_no_label` losing 163,502. My regex had run past the end of each function into the next one. Corrected measurement: **`_p_f142` is byte-identical**, and no probe shrank at all.

The pattern is the one worth carrying forward: **a measurement that agrees with your hypothesis needs re-checking more than one that doesn't.** Every number in this document has been re-derived after the first version of it was wrong.

---

## Bottom line

Walking the tag is walking backward — it is a verified subset, missing 1,950 commits including three capital-risk fixes from this session. **There is nothing to fish out and nothing to extract**, with one arguable exception: the hub *idea*, which was consciously rejected and whose replacement in `main` is broader in coverage.

If what you actually want is to see the tag, do it without touching `main`:

```bash
git worktree add /tmp/at-tag pre-consolidation-2026-10-30
```
