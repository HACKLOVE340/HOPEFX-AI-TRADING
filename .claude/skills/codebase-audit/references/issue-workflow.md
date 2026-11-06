# Optional GitHub Issue Workflow

Use this reference only when the user requests issue creation or clearly authorizes it. An audit finding does not automatically require an issue. A user-authorized PR may be opened without first filing an issue.

## Before creating an issue

- Confirm the target repository and intended base branch.
- Check existing issues and PRs for duplicates or active remediation.
- Prefer one actionable issue per independent root cause or coherent work batch; do not create one issue for every occurrence of a repeated defect.
- Use existing repository issue templates and labels. Do not invent labels or change repository settings to make a label command succeed.
- Do not include credentials, personal data, or private artifacts in the issue body.

## Issue content

Include a concise problem statement, evidence and affected paths, certainty, severity/priority with rationale, user/system impact, suggested remediation, and acceptance evidence. Use the project’s actual test/build/security commands rather than generic npm assumptions.

## Create and report

Use `gh issue create --repo <owner>/<repo> --title ... --body-file <path>` only after the required authorization is present. Capture the resulting number/URL and report it. If issue creation fails, do not repeatedly retry blindly and do not switch to another repository.
