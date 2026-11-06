# Arena issue / workflow disposition

**As of:** 2026-11-02
**Branch:** `arena/eeb9ce1b-hopefx-ai-trading` with validated code commits `75abbc6` and `c9fb8ea`
**Scope:** local validation and issue context previously inspected. Hosted logs were unavailable where noted. No workflow was triggered, no PR was created, and no issue was closed.

## Related open issues

| Issue | Requirement / current disposition | Evidence limit / next action |
|---|---|---|
| #327 | TradeExecutor authorization exceptions must reject before broker submission. The focused local gate suite now passes, including the authorization-exception-no-submit cases in `runtime-authorization-live-gates.log`. Keep open pending integration. | Confirm safe rejection on the canonical staging entrypoint with durable audit evidence; keep broker calls disabled. |
| #329 | SmartRouter/OMS authorization and human-approval exceptions must block. The same local suite passes OMS authorization/human-approval exception cases. Keep open pending integration. | Prove rejection occurs before any route/submission in staging with durable audit evidence. |
| #391 | Scheduled run `41263452007`: smoke passed, candidate failed. | Hosted logs unavailable. Local checks establish local freshness/readiness only, not hosted failure cause. Do not infer cause or retrigger. |
| #387 | Replay empty-state/recovery. Owner linked a tested artifact on another branch; local source/tests exist. | No browser/backend/API canary on this branch. Require a staging canary. |
| #324 | Clean repository-wide MyPy required. | Static-analysis work remains deferred behind runtime gates as requested. |
| #323 | Frontend build/test/generated CSS checks. | Current `npm run build` passes and full Vitest passes 257 files / 3,507 tests (`artifacts/reports/frontend-build-current.log`, `frontend-test-current.log`). Browser/API-connected acceptance remains separate. |

## Hosted workflow history

Previously checked retrain workflow run IDs: `36287554411` (#343), `34005443981` (#319), `33287030398` (#295), `32612875561` (#275), `31921857353` (#270), `29671027800` (#186), `29177553502` (#185), `28729396591` (#184), `28727599696` (#183). Hosted logs were unavailable; no conclusion about runtime correctness can be drawn. No workflow was re-run because the user prohibited billed or runner-consuming actions.

## Disposition rules

- Keep security/risk authorization issues open until integration evidence proves rejection before routing.
- Do not close issues from tests/docs alone when acceptance requires runtime behavior.
- Do not dispatch CI/retraining or other hosted workflows from this task.
- Do not create a PR or merge the Arena branch into `main`; owner-approved staging and integration review must precede production.
