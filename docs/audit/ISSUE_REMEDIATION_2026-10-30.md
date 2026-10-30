# Open issue triage and remediation · 2026-10-30

This snapshot is for the session branch `arena/eeb9ce1b-hopefx-ai-trading`. It records all 13 issues open on GitHub at review time. Fixes on this branch do not change the default branch, so remote issues are not closed before the work is integrated. No issue or source branch was deleted.

## Code findings and local verification

| Issue | Finding on this branch | Action / evidence | Remote status |
|---|---|---|---|
| [#387](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/387) Replay empty-state/failure UX | Confirmed. The empty-state action left Replay; mutation failures were console-only; failed list reads looked empty. | Fixed in `frontend/src/pages/ReplayPage.tsx`: CTA opens the existing form, failed list has an alert/retry state, and mutation refusals are announced without losing the selected session. Added create/list/step/run/delete regression coverage. `pages_enterprise_new.test.tsx`: 29/29 pass; production build and TypeScript pass. No browser/API runtime proof claimed. | Open pending branch integration and browser/API proof. |
| [#327](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/327) TradeExecutor authorization exception | Already fail-closed in the current tree; exception returns rejected result before broker submission. | Verified along with router/OMS controls: `tests/unit/test_order_control_exceptions.py` and `tests/unit/test_trade_executor_comprehensive.py`: 91 passed. | Open pending branch integration. |
| [#329](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/329) Router/OMS authorization exception | Already fail-closed in the current tree; router returns rejected; OMS blocks authorization and human-approval exceptions. | Same 91-test focused run as #327. | Open pending branch integration. |
| [#323](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/323) Tailwind test token breaks build | Current width-contract tests use explicit class literals; no dynamic `var(${token})` class remains. | `frontend` typecheck + production build pass. | Open pending branch integration. |
| [#324](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/324) Repository-wide mypy | Not resolved. The named invalid ignore is absent from `tests/unit/test_redis_tick_writer.py`, but repository-wide verification is not clean. Mypy 1.20.2 first exposed a parser stop caused by a `# type:` prose comment in `ai/gateway/adapters.py`; that comment is corrected. Running `mypy .` still reports 56,165 errors across 2,099 files; targeting the Redis test imports 556 files and reports 7,500 errors. This is broad type-debt, not a NumPy/Python-3.11 parser-only issue. | Keep open; do not hide the debt with a blanket ignore or loosen project checks. A targeted rollout is needed. |
| [#343](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/343), [#319](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/319), [#295](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/295), [#275](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/275), [#270](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/270), [#186](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/186), [#185](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/185), [#184](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/184), [#183](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/183) Scheduled retrain failures | These nine alerts describe repeated production retrain failures, not nine distinct repository code fixes. The newest scheduled attempt found was run `40153055182` on 2026-10-25; GitHub reports its smoke job and failure-notification job failed in about two seconds with no steps, while the candidate retrain was skipped. Job logs could not be retrieved from the restricted runner-results host. | Cannot safely retrain or change production data/credentials from this branch. Requires account-level GitHub Actions runner/billing investigation and a successful, validated retrain. | Keep open until the owner restores Actions and the scheduled retrain succeeds; then consolidate/close duplicate alerts. |

## Documentation ownership debt

The 75 previously ownerless T2 registry entries were assigned to the repository account `hacklove340` at the owner's direction. `scripts/docs_registry.py --check` reports 0 ownerless T0–T2 entries. This satisfies the registry ownership requirement; naming subject-specific maintainers remains a separate organizational handoff, not silently inferred from the account-level owner.

## Verification snapshot

- Frontend build (`tsc --noEmit && vite build`): passed. Existing chunk-size and Vite config warnings remain non-blocking.
- Full frontend suite: 255 files, 3,493 tests passed before the final two new Replay regression cases; after those cases, the focused page-family suite passed 29/29. No test failures.
- Focused authorization Python suites: 91 passed.
- Documentation registry and freshness: 0 blocking. Metrics returned 0 drift after updating the three unowned-count claims.
- Whole-repository mypy is **not** a passing gate (details in #324 row); do not represent it as verified.
