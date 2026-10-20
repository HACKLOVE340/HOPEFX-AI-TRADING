# Isolated Remediation and PR Procedure

Use this reference only after the user asks for a code change or authorizes a specific remediation. Keep audit/report-only tasks read-only. Do not change trading, order, risk, credential, approval, trust-root, or deployment controls without explicit human review.

## Prepare an isolated change

1. Inspect `git status`, the current branch, remotes, target branch, and existing worktrees. Never overwrite unrelated user work.
2. Fetch the intended remote/target branch; do not assume the remote is named `github` or `origin`.
3. Create one clean worktree and feature branch for a coherent, reviewable PR. A GitHub issue is not a prerequisite unless the user or project requires one and has authorized it.
4. Reproduce the relevant behavior using the project’s declared environment and test command. Avoid network, broker, account, or destructive integrations; use deterministic fixtures.

## Implement and verify

- Fix the confirmed root cause with the smallest safe change; add a regression test for behavior that can be reproduced.
- Run targeted tests first, then the relevant repository CI checks (test, lint, type check, build, security/documentation gates). Discover commands from current CI and project manifests; never assume `cd mcp`, npm, or a universal command.
- Compare failures against the baseline. Do not repair unrelated pre-existing failures in the same PR.
- Inspect `git diff --check`, the complete diff, generated artifacts, secrets, and working-tree status before commit.
- State exact results; never mark an unrun or environment-blocked check as passing.

## Commit and PR

When the user explicitly requests a PR, push the feature branch and open one focused PR against the correct target branch. Otherwise do not push or create external objects unless authorized. Follow repository commit conventions only when they do not conflict with higher-priority instructions or the current user.

Do not force-push, rewrite published history, amend a pushed commit, merge, deploy, or edit an existing PR head unless explicitly asked. If the change depends on another open cross-repository PR, state the dependency and intended order. Do not claim CI is green while checks are pending or failing.

## Cleanup

After delivery, return to the original worktree and remove only the temporary worktree created for this change, and only after confirming its changes are committed/pushed and the path is correct. Never force-remove unknown work.
