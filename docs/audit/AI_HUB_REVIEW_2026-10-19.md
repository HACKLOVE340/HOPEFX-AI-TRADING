# AI Hub access review, 2026-10-19

Status: owner decisions recorded 2026-10-19 (see "Owner decisions" below). The
review itself changed no code. Scope of the code changes is in
`docs/ai/MASTER_OUTSTANDING.md` ("Remediation pass — 2026-10-19").

Scope: the AI Hub access boundary as decided in `docs/ai/AI_HUB_DECISIONS.md`
(D0 and D5: the AI Hub is Super Admin only; two-factor on `api/superadmin` only,
AI Hub endpoints unchanged), compared with the work that landed on
`origin/arena/340fc2bc-hopefx-ai-trading` on 2026-10-19 (author HACKLOVE340, six
commits, 10:18 to 13:43 UTC).

## Method

Read the diffs and the route tables at the branch tip. Nothing was executed.
Branch tip inspected: `cccfa53c1`. Comparison branch: `origin/arena/eeb9ce1b-hopefx-ai-trading`
at `f3bd1f1`, which carries the Super Admin hub gate (`_hub_operator`).

## Findings

Severity follows the decision text. "Gap" means the code does not match D0/D5.

### F1. The `/ai` Hub page is open to every signed-in user (gap, high)

- `frontend/src/App.tsx`: `/ai` is wrapped only in `AuthGuard`.
- `frontend/src/components/sidebar/navConfig.ts`: the `ai` hub meta has no
  `superAdminOnly` or `adminOnly` flag.
- `frontend/src/pages/Hub.tsx` (`cccfa53c1`) filters items by `canSeeNavItem`,
  so the page still renders for any role, with the items it is allowed to show.

### F2. Admin can open the AI Core, AI Operations and Step-up pages (gap, high)

- `App.tsx` line ~757: `/ai-operations` is `adminOnly`.
- `App.tsx` line ~761: `/step-up` changed from `superAdminOnly` to `adminOnly` in
  `24a76595e`. The page comment says challenge, proof and intervention APIs stay
  Super Admin with 2FA. The UI now gives admins a read-only landing.
- `App.tsx` line ~778: `/ai-core` is `adminOnly`.
- `navConfig.ts`: "AI Operations" and "AI Core" are `adminOnly`, and moved from the
  `ai` hub to `operations` in `24a76595e`.

### F3. The server AI Core read surface admits admins (gap, high)

- `api/ai_core.py` on the branch tip: `_VIEWER_ROLE = "admin"`, and 19 routes use
  `Depends(_viewer)`, which is `require_role("admin")`.
- There is no `_hub_operator` Super Admin gate on this branch. That gate exists on
  `f3bd1f1` and in our working tree, and it covers the hub endpoints.
- Today's commits do not touch `api/ai_core.py`, so the server policy did not change
  today. The UI moved; the server did not narrow.

### F4. Approvals UI calls platform endpoints not verified here (unknown)

- `frontend/src/pages/intelligence/workspaces/ApprovalsWorkspace.tsx` (`cccfa53c1`)
  calls `safePlatformApi.decideProposal` for approve and reject.
- The server gate for that endpoint was not checked in this review. It must be
  checked before the workspace is treated as Super Admin only.

### F5. Whitelabel tightened (ok)

- `navConfig.ts` (`24a76595e`): Whitelabel moved from `adminOnly` to
  `superAdminOnly`. This is not an AI Hub change, and it matches the stricter
  direction.

### F6. Two branches now hold different AI Hub policies (process risk)

- `f3bd1f1` (on `arena/eeb9ce1b`) has the Super Admin server gate and the D5 decision
  text. `340fc2bc` (today's work) does not include `f3bd1f1` and has the admin-visible
  pages above.
- Whichever branch is merged later could silently reverse the other. The owner should
  name one branch as the source of truth for AI Hub access.

## Not in this review

- Behaviour of the pages in a browser. Nothing was run.
- Full review of the 6,000-plus commits on `340fc2bc` outside today's six.
- Whether `f3bd1f1` is complete as a whole. Its tests were re-run on 2026-10-19
  as the base of the remediation pass (see `evidence/flows/truth-remediation-2026-10-19/`).

## Owner decisions, 2026-10-19

1. **`/ai` Hub Super Admin only: confirmed.** On `f3bd1f1` and on the
   remediation branch, `/ai` is `superAdminOnly` in `frontend/src/App.tsx`. F1
   applies to `340fc2bc` only.
2. **Scope of "AI Hub": the Hub only, as D5 records.** `/ai`, the presence
   overlay, and the two Hub endpoints are Super Admin-only. `/ai-core`, AI
   Operations and the other AI Core endpoints stay admin-level. F2 and F3 are the
   accepted design for those surfaces. They are not gaps under D5. Recorded in
   `docs/ai/AI_HUB_DECISIONS.md`.
3. **Source of truth.** The Super Admin Hub gate and the D5 decision text live on
   `arena/eeb9ce1b-hopefx-ai-trading` (lineage `f3bd1f1`). Any merge of
   `340fc2bc` into that line must not reverse the gate. F6 stands as a process
   risk until that merge is decided.
4. **Server change to `340fc2bc`.** Not requested. The owner's choice is the
   Hub-only scope, which the remediation branch already enforces.

Any change to trader-facing AI pages needs `flow-prototype` approval before
production implementation (repository rule).
