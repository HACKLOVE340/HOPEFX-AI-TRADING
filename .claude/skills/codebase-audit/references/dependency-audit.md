# Dependency and Supply-Chain Audit

## 1. Establish coverage

Inventory manifests, lockfiles, workspaces, build images, and CI scans. Use GitHub Dependabot/Security alerts when access permits; if the API returns 403/404 or alert access is disabled, report the exact limitation instead of inferring zero alerts. Separate direct from transitive dependencies, runtime from development/build dependencies, and vulnerable versions from reachable/exploitable paths.

This repository is multi-ecosystem. As applicable, inspect:

- Python: `requirements.txt`, `requirements-ci.txt`, `requirements.lock`, `pyproject.toml`, and any `uv.lock`;
- JavaScript/TypeScript: each workspace’s `package.json` and `package-lock.json` (`frontend/`, `dashboard/`, `mobile-app/` as present);
- container/base-image references and GitHub Actions dependencies pinned in workflows.

Use each package manager’s lockfile-aware command and the repository’s existing CI scan first. Do not use an npm command for Python packages or assume one root package manifest.

## 2. Python checks

Follow the Python security job in `.github/workflows/ci.yml` when available. In this repository, CI scans the flexible requirements input with `pip-audit --requirement=requirements.txt`; it also maintains a compiled `requirements.lock`. If auditing resolved versions, use the tracked lock or export the project’s lock using its documented tool, then scan that exact export. Do not silently scan only `requirements-ci.txt` when the runtime manifest differs.

Typical read-only commands (choose the ones supported by the project):

```bash
pip-audit --requirement=requirements.txt
pip-audit --requirement=requirements.lock
uv lock --check
uv export --locked --format requirements-txt -o /tmp/project-locked-requirements.txt
pip-audit --requirement=/tmp/project-locked-requirements.txt
```

If a command requires network access or a tool not installed in the isolated environment, report it as blocked/not run. Do not install or upgrade project dependencies just to make an audit command succeed without recording that environmental change.

## 3. JavaScript checks

Run the audit in each workspace that has a committed npm lockfile:

```bash
cd <workspace> && npm audit --json
```

Use `npm ci` only when installation is needed for a project-native test/build. Treat audit output and the repository’s blocking policy separately: a vulnerability without an available fix is still a finding, but may not violate CI’s “fixable high/critical” gate. Record the package, severity, direct/transitive path, runtime/dev context, fixed versions, and affected workspace.

## 4. Triage and fix

For each advisory, verify the installed/locked version, affected version range, available fix, usage path, and migration risk. Prioritize critical/high issues and reachable production code. Consider a compatible direct upgrade, parent upgrade, coordinated major migration, or replacement; use an override only when necessary and test the exact resolved tree.

Do not run `npm audit fix`, bulk-upgrade dependencies, add overrides, or change/dismiss GitHub alerts automatically. Do not dismiss an alert without an explicit, evidence-backed rationale and authorization. Prefer a focused PR with lockfile changes and project-native tests, build, and security checks.

## 5. Finding record

```text
Package: <name>
Ecosystem/workspace: <Python or npm; path>
Advisory: <CVE/GHSA or scanner reference>
Severity: <Critical|High|Medium|Low>
Affected/fixed versions: <ranges>
Dependency path: <direct|transitive via ...>
Runtime: <production|development|build>
Reachability: <confirmed|not demonstrated|unknown>
Status: <fixed|deferred|unverified>
Evidence/next step: <command, source, owner action>
```
