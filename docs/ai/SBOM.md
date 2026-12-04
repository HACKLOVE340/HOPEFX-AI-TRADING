# Software bill of materials (Group 2, item 16)

Owner: owner. Source: `docs/ai/specs/GROUP2_platform_engineering_operations_governance.md`, Chapter 12.

## What exists now

- `scripts/generate_sbom.py` writes a CycloneDX 1.5 JSON document from the
  installed Python distributions (`importlib.metadata`). It is stdlib only, so it
  has no install step.
- `--check-requirements requirements-ci.txt` measures coverage. Every package the
  requirements file declares must be an installed component, or the script exits
  1 and names each missing package.
- `--allow-missing NAME,...` lets a package be absent on this platform. The script
  prints each allowance, so none is silent.
- `.github/workflows/security-scan.yml`, job `sbom`, installs `requirements-ci.txt`,
  generates the SBOM, runs the strict check, and uploads the file as artifact
  `python-sbom` (retained 90 days). The output is not committed (`sbom/` is git-ignored).

## What is measured, and where

Coverage is `declared packages present / declared packages`. On a machine without
`hdwallet` (its build needs Python headers that some hosts lack), the check reports
106/107 and exits 1 unless `hdwallet` is allowed. On the CI runner the full set is
installed and the check runs with no allowance. Tests: `tests/unit/test_generate_sbom.py`.

## Measured provenance facts (2026-10-25)

Measured, not assumed:

- `uv.lock` pins 342 packages with 2,263 sha256 entries. It is the only file with
  hashes.
- `requirements.lock` pins exact versions but has **no hashes**.
- `requirements-ci.txt` (what CI installs) has 108 direct requirements, **none
  pinned with `==` except one**, and no hashes. CI does not install from `uv.lock`
  (no `uv sync` in `ci.yml`).
- Of the 108 direct CI names, **99 are in `uv.lock` and 9 are not**: `anthropic`,
  `graypy`, `APScheduler`, `aiosmtpd`, `hypothesis`, `fakeredis`, `pylint`, `flake8`,
  `flake8-bugbear`. Four of these are runtime packages, not only dev tools.
- `pip-audit` in `ci.yml` audits `requirements.txt` (the ranged base set). It does
  not audit `requirements-ci.txt`, `requirements.lock` or `uv.lock`, so the packages
  CI actually installs beyond that base are not audited by it.

> **2026-12-04: `uv.lock` deleted** (owner decision d, `docs/ai/MASTER_OUTSTANDING.md` §A30). The figures
> above describe it as it was on 2026-10-25. Nothing installed from it (no workflow, Dependabot entry,
> pre-commit hook, Dockerfile, compose file or script reads it), and 118 of the 167 Dependabot alerts were
> stale rows from it. The installed locks are `requirements.lock` (Docker image; Trivy's pinned scan in
> `ci.yml` reads it) and `requirements-ci.lock.txt` (CI, hashed). `.gitignore` keeps it out because
> `uv run` recreates it; `tests/unit/test_uv_lock_has_no_reader.py` fails if a reader appears.

**Decided by the owner, 2026-10-25: hashed lock.** Implemented as follows.

- `requirements-ci.lock.txt` is generated with
  `uv pip compile requirements-ci.txt --universal --generate-hashes --python-version 3.11`.
  It pins 251 packages with 4,883 sha256 hashes, and covers the nine packages that
  were missing from `uv.lock`.
- All 15 CI install sites in `.github/workflows/` use
  `pip install --require-hashes -r requirements-ci.lock.txt`.
  `tests/unit/test_requirements_ci_lock.py` fails if a direct requirement is unpinned,
  a pin lacks a hash, or a workflow reinstalls the unhashed file.
- **Verified here:** a fresh Python 3.11 venv installed 249 of the 251 pins with
  `--require-hashes`, exit 0. The other eight are `hdwallet` and its source-only
  dependency `ed25519-blake2b`. That build needs `Python.h`, which this sandbox lacks.
  **Not verified here:** the install of those two on a runner with Python headers. The
  GitHub runners have them, and the unlocked install built the same package before.
  The first CI run after this change is the real check.
- `pip-audit` in `ci.yml` still audits only `requirements.txt`. Extending it to the lock
  is a separate, open step.

## What is still open (not claimed here)

- **Dependency provenance.** Nothing verifies that a package came from the source it
  claims. The SBOM lists what is installed, not whether it is what the index says.
- **Transitive additions.** No policy yet requires review of a new transitive
  dependency introduced by a minor bump.
- **Other ecosystems.** The SBOM covers Python only. The npm lockfile
  (`frontend/package-lock.json`) is not in this document.
- **Vulnerability matching.** The SBOM is an inventory. Matching it to advisories is
  the job of the existing `safety` and `trivy` jobs, and is not wired to the SBOM.

## Run

```
python scripts/generate_sbom.py --out sbom/python-sbom.cdx.json \
  --check-requirements requirements-ci.txt
```
