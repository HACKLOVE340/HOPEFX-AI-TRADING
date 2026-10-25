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
