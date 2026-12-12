# Dependency advisories — what was measured, and what has not been decided

> **2026-12-11 owner disposition supersedes the 2026-12-04 acceptance.** The four ChromaDB
> advisory rows and the ecdsa Minerva row are **BLOCK RELEASE — NO RISK ACCEPTANCE**. Their
> suppressions were removed from `.trivyignore.yaml`; CI's Trivy scan must fail while these
> advisories remain. Release unblocking requires a measured fixed version or dependency removal,
> a passing un-ignored scan, and a refreshed dependency audit. This records a decision about
> release eligibility, not a claim that the vulnerabilities are fixed.

Generated from `artifacts/dependency_advisories.json`, which is the output of the commands named below.
Nothing in this file is a recommendation to upgrade; the dispositions say what has not yet been decided,
because an unreviewed advisory recorded as "accepted risk" is how a scanner becomes a checkbox.

## How this was measured

```sh
.venv/bin/pip-audit -r requirements.txt --no-deps -s pypi -f json   # 2.10.1, 2026-11-19
cd frontend && npm audit --omit=dev && npm audit                     # 2026-11-19
```

Limits, stated before the numbers: **this is a lower bound.** The sandbox can reach `pypi.org` and
`registry.npmjs.org` but not `api.osv.dev`, so the Python half reads PyPI's own advisory feed rather
than the union the security ecosystem uses. GitHub's Dependabot banner reported **144 open alerts on
the default branch (10 critical, 67 high, 62 moderate, 5 low)** when this branch was pushed, and the
API that would enumerate them returned `403 Resource not accessible by integration` for the token
available here — so the 144 is quoted from GitHub's own message and cannot be reconciled line by line
with the 8 below. The difference is not evidence that either number is wrong; it is evidence that
nobody in this repository can currently see the alert list, which is recorded as a gap.

## Python — production requirements (10 advisory entries, 8 unique, 3 packages)

| Advisory | Package | Resolved | Fix versions offered | Reachable from our code? | Disposition |
| --- | --- | --- | --- | --- | --- |
| `PYSEC-2026-311` | `chromadb` | 1.5.9 | none published (re-checked 2026-12-04) | see below | **BLOCK RELEASE — NO RISK ACCEPTANCE (owner decision 2026-12-11).** Removed from Trivy suppressions; keep release blocked until fixed version/removal and an un-ignored scan pass. |
| `PYSEC-2026-3813` | `chromadb` | 1.5.9 | none published (re-checked 2026-12-04) | see below | **BLOCK RELEASE — NO RISK ACCEPTANCE (owner decision 2026-12-11).** Removed from Trivy suppressions; keep release blocked until fixed version/removal and an un-ignored scan pass. |
| `PYSEC-2026-3814` | `chromadb` | 1.5.9 | none published (re-checked 2026-12-04) | see below | **BLOCK RELEASE — NO RISK ACCEPTANCE (owner decision 2026-12-11).** Removed from Trivy suppressions; keep release blocked until fixed version/removal and an un-ignored scan pass. |
| `PYSEC-2026-3815` | `chromadb` | 1.5.9 | none published (re-checked 2026-12-04) | see below | **BLOCK RELEASE — NO RISK ACCEPTANCE (owner decision 2026-12-11).** Removed from Trivy suppressions; keep release blocked until fixed version/removal and an un-ignored scan pass. |
| `PYSEC-2026-1325` | `ecdsa` | 0.19.2 | none published (wontfix upstream; re-checked 2026-12-04) | see below | **BLOCK RELEASE — NO RISK ACCEPTANCE (owner decision 2026-12-11).** Removed from Trivy suppressions; keep release blocked until fixed version/removal and an un-ignored scan pass. |
| `CVE-2026-126190` | `soupsieve` | 2.10 | 4.0.0 | see below | **FIXED 2026-12-04** — production lock already 4.0.1; CI lock 2.10 -> 4.0.1 (>=3.11.5) in `5b3daf743`; floors in both manifests; `tests/unit/test_ci_lock_carries_published_security_fixes.py` |
| `CVE-2026-126191` | `soupsieve` | 2.10 | 3.0.2 | see below | **FIXED 2026-12-04** — production lock already 4.0.1; CI lock 2.10 -> 4.0.1 (>=3.11.5) in `5b3daf743`; floors in both manifests; `tests/unit/test_ci_lock_carries_published_security_fixes.py` |
| `CVE-2026-126193` | `soupsieve` | 2.10 | 3.0.2 | see below | **FIXED 2026-12-04** — production lock already 4.0.1; CI lock 2.10 -> 4.0.1 (>=3.11.5) in `5b3daf743`; floors in both manifests; `tests/unit/test_ci_lock_carries_published_security_fixes.py` |

### What "reachable" means for each of these

- **`ecdsa`** — not on the authentication path as configured: `auth/jwt.py:68` and `auth/service.py:312` both set `ALGORITHM = "HS256"`, so no ECDSA signature is verified by this app; `ecdsa` is not named in `requirements.txt` at all (it arrives transitively).
- **`chromadb`** — *Corrected 2026-12-04: there IS a runtime user. `research/vector_store.py:252` loads it with `importlib.import_module("chromadb")` and builds an embedded `PersistentClient`, which an `import chromadb` grep cannot see; the sentence below is kept as written on 2026-11-19 and is wrong on that point.* Originally: no runtime importer: the only files importing it in this repository are `scripts/ci/gate_chroma_embedded_only.py` and its test, and that gate exists to keep the store embedded-only; `requirements.txt:99` pins `chromadb>=0.4.0`, unbounded, so the version audited here (1.5.9) is what the resolver chose, not what a fresh install must use.
- **`soupsieve`** — no first-party importer: `BeautifulSoup`/`bs4` appears nowhere in the repository's own modules, and the line exists as a transitive pin — `requirements.txt:317` reads `soupsieve>=2.8.4 # not directly required, pinned by Snyk to avoid a vulnerability`. The advisories' own fix ranges disagree (two say 3.0.2, one says 4.0.0) and both satisfy the unbounded `>=` pin, so a bump is available without touching a constraint.

## Node — frontend

- `npm audit --omit=dev`: **0 vulnerabilities.** The shipped bundle's dependency set is clean against
  the npm advisory DB as of 2026-11-19.
- `npm audit` (dev included): **10 moderate.** Tooling only — no runtime path — but a dev dependency
  that executes at build time is still a supply-chain surface, so it is recorded rather than dismissed.

## What is deliberately not claimed here

- That any of these advisories is exploitable against this deployment. Reachability was measured by
  import and configuration (HS256, no `bs4` importer, Chroma runtime access through an embedded
  `PersistentClient` only); exploitability still requires interpreting the individual advisory details.
- That the version pins can simply be bumped. `chromadb>=0.4.0` and `soupsieve>=2.8.4` are unbounded
  lower pins, so an upgrade is *permitted* by the constraint — whether it is permitted by the test
  suite is a different question, and the suite is what has to answer it.
- That these advisories are fixed or accepted as risk. The owner's 2026-12-11 disposition is to block
  release, not accept residual risk. The Trivy suppressions are removed, and CI must remain red until
  remediation is measured. `scripts/correction_register.py` checks that each snapshot advisory has a
  recorded disposition; it does not assert that the vulnerability is remediated.
