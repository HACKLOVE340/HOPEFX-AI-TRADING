# Verification and Final Report

## Verification status vocabulary

Use these states precisely:

- **Passed** — the named command/check completed successfully for the stated commit/environment.
- **Failed** — the named check ran and returned a failure; diagnose whether it is code, test, configuration, or infrastructure before assigning cause.
- **Blocked** — the check could not run because a dependency, permission, service, credential, or environment prerequisite was absent.
- **Not run** — the check was not attempted.
- **Unknown/unverified** — evidence is missing or inaccessible (for example, a hosted job failed before emitting steps/logs, or deployment is not observable).

A passing unit suite does not prove a successful deployment, isolation, production safety, profitability, or live integration. A red job with no steps/logs does not establish a source-code defect.

## Local verification

For each modified repository, record the exact commit, environment, commands, test counts, and results. Run targeted regression tests plus the relevant project-native lint/type/build/security/documentation checks. Check the diff and working tree. For blocked prerequisites, report the actual failure and do not claim the suite passed.

## Hosted verification

After an authorized PR is opened, inspect `gh pr checks <number>` and the associated run logs. Report each required/optional check’s current state. If pending, leave it pending rather than declaring success. If hosted logs or security alerts are inaccessible, state that limitation. Do not automatically loop, push further commits, change repo settings, merge, or deploy without authorization.

## Final report

Include:

1. audit scope: repositories, branches, commit SHAs, PRs, depth, and exclusions;
2. executive lifecycle-readiness conclusion with a clear go/no-go boundary;
3. findings grouped by priority, each with evidence, certainty, impact, and closure criteria;
4. tests/scans by repository with command and verification state;
5. current open PR/branch dependencies and external CI status;
6. changes made, PR/issue links only when created, and remaining owner decisions;
7. unknowns and evidence needed to close them.

Do not claim “all files reviewed,” “all tests pass,” “secure,” “production-ready,” or equivalent unless the evidence actually supports that scope and wording.
