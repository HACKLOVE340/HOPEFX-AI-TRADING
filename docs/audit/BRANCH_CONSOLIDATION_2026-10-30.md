# Branch consolidation and Markdown audit · 2026-10-30

## Scope and hard constraints

The working branch is `arena/eeb9ce1b-hopefx-ai-trading`. No GitHub PR was merged into `main`; the only merges here are local integrations into this branch. No remote branch, PR, file, or directory was deleted. A rollback tag was established before consolidation (`pre-consolidation-2026-10-30`, originally at `76d0a1d`).

The owner asked to consolidate open PRs and other branches into this branch, but also explicitly prohibited deleting anything and reserved any deletion decision to the owner. Therefore source branches remain on `origin` until the owner explicitly approves cleanup. “Only this branch remaining” cannot be completed without that approval.

## Imported into this branch

| source | result in this branch | evidence |
|---|---|---|
| PR #386 `feature/kit-console-identity` | Integrated; pinned execution-kit identity, submission gating, fail-closed feed selector, and tests. Merge `cf1cf77f5`. Conflicts kept the governance-tier runner and the PR's catalog identity checks together; the old one-step test was updated to confirm the execute-tier action. | `tsc --noEmit` passed; `governed_action_panel.test.tsx`: 19/19 passed. |
| PR #388 `feature/kit-manifest-api` (draft) | Integrated; fixed synthetic execution-kit bridge, runbook, and evidence. Merge `534acb68d`. Registry evidence was unioned; `.secrets.baseline` and test conflicts were resolved without dropping either side. | Runner/API suites: 127 passed, 9 intentional integration skips. Both TOML registries parse; gate IDs are unique. |
| PR #385 `codex/scale-concurrency-20261013` (draft, based on `arena/ba94b376-hopefx-ai-trading`) | Imported the PR's 18-file delta, not its unrelated alternate branch history. Merge `6a3087c4e`; shared-state runbook and evidence are included. | Focused support/shared-state suites: 74 passed, 26 skipped for external Redis/PostgreSQL/Helm services. |
| `arena/hopefx-ai-gateway-performance-group2-20261022` | Reconciled by merge `ba96ac12d`. The transport work was already present on this newer branch; this merge records the source branch and retains the bounded shutdown timeout instead of the older unbounded wait. | One-line conflict resolved toward the safer existing timeout; no file deletions. |
| `arena/hopefx-ai-chart-provenance-group1-20261022` | Reconciled by tree-empty merge `9db10742d`: the fail-closed chart-provenance change was already represented here as `489ce44c8`, with a newer test suite. | No duplicate code was introduced. |
| `arena/hopefx-ai-mobile-group0-20261022` | Reconciled by tree-empty merge `377f74f19`: the authenticated read-only assistant was already represented here as `5ccb49f`. This branch's newer Expo 57 / React Native 0.86 dependency set was kept rather than downgraded to Expo 55. | Source-screen hashes match. |

These are integrations into the current branch only. PRs #385, #386, and #388 remain open. PR #389 is closed as superseded after its guidance was applied here with the previous content archived; no PR was merged into `main`.

## Deferred work and guarded recovery

### PR #389 · `chore/lifecycle-audit-guidance-20261020`

Integrated into this session branch after the owner asked to clear the held work. Its eight source documents are updated in place; before doing so, byte-exact pre-integration copies were added at `docs/archive/lifecycle-audit-guidance-2026-10-30/`. The archive index maps every copy to its original path. This preserves all 772 removed lines while retaining the PR's 197 additions and edits. No source file or branch was deleted. The PR is closed as superseded by this branch, not merged into `main`; its source branch remains on `origin`.

### `arena/340fc2bc-hopefx-ai-trading`

This is a much larger, older snapshot: 1,540 paths changed in a trial merge, including 511 `audit-2026-10` evidence files and 496 frontend paths. The full trial had **160 failures / 4,161 passes / 27 skips** across 367 files, spanning routing, theme/accessibility tokens, controls, private `braces` hardening, voice ownership, and page behavior. I did not bulk-merge it. The source branch remains untouched on `origin`; the exact trial delta is still backed up at `/home/user/preabort-arena340-merge-20261030.patch` (60 MB).

Recovered only its focused Replay repair handoff for issue #387 and reconciled it against the current page rather than force-applying its stale patch. The resulting local repair covers the empty-state CTA, failed-list retry, and visible create/step/run/delete errors, with 29 focused page-family tests passing and the production build passing. This does **not** certify the 1,540-path branch or close #387 before mainline integration and browser/API proof. Keep the source branch; no branch deletion or main merge was performed.

## Markdown inventory and registration

Audited the tracked repository Markdown set on this branch after the accepted integrations (using `git ls-files '*.md'`, so installed dependencies and local caches are excluded):

- **729** tracked `.md` files, including this report, the issue audit, and the lifecycle archive.
- **671** governed paths discovered by `scripts/docs_registry.py`; all **671** have one registry entry, with **0** unregistered and **0** dangling entries.
- The remaining 58 tracked files are outside the registry's governed set (primarily explicitly excluded vendor/tool material); they were not silently added as project-owned documentation.
- At the owner's direction on 2026-10-30, the 75 previously ownerless T2 records now name `hacklove340` as accountable repository owner; 0 ownerless T0–T2 records remain. Subject-specific maintainer assignment remains a separate follow-up. The eight pre-condensation guidance files and archive index are all registered as T3 records; the owner-decision / density-audit documents are registered as dated T3 records. The shared-state runbook remains registered as an active T2 document.
- Corrected five stale path references found by `scripts/docs_freshness.py`: three historical dependency-install statements are now prose rather than machine-readable nonexistent paths; the design-token helper path now names its actual location; the venue blocker points to the real example file without claiming the populated owner-evidence artifact exists.
- Refreshed eight measured figures in `docs/ai/MASTER_OUTSTANDING.md` without removing the surrounding text.

Final documentation checks: `docs_registry.py --check` **0 blocking**, `docs_freshness.py --check` **0 blocking**, and `doc_metrics.py --check` **0 drifted**.

## Final engineering verification on the accepted branch tree

- Frontend `tsc --noEmit` and production build: **pass**.
- Most recent full frontend run: **255 files / 3,493 tests passed** before the final two Replay regressions were added. Current focused enterprise-page suite: **29/29 passed**.
- All five frontend ratchets (`size`, `colour`, `emoji`, `page-shell`, `drilldown`) pass on the current tree (colour: 1,456/1,456; size: 1,154/1,154; zero emoji; shell and drilldown at baseline). Spacing/layout primitives were not changed by Replay remediation. No browser visual check was available in this environment.
- Focused order authorization suites: **91 passed**.
- Repository-wide mypy remains open and fails on substantial pre-existing debt; see `docs/audit/ISSUE_REMEDIATION_2026-10-30.md` and issue #324.
- The 160-failure frontend run belongs only to the aborted full `arena/340` trial, not this final branch tree.

## Source branches still present

The remote still has 12 branches: `arena/340fc2bc-hopefx-ai-trading`, `arena/ba94b376-hopefx-ai-trading`, this session branch, the three 2026-10-22 group branches, `chore/lifecycle-audit-guidance-20261020`, `codex/scale-concurrency-20261013`, `feature/kit-console-identity`, `feature/kit-manifest-api`, `gh-pages`, and `main`. They are intentionally not deleted. Once the owner approves a cleanup list, the completed source branches can be removed; `main`, `gh-pages`, and this session branch should not be treated as ordinary feature-branch cleanup.
