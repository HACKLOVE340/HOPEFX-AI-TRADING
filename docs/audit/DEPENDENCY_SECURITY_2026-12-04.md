# Dependency security pass — 2026-12-04

> **Superseded 2026-12-11 by owner direction:** the earlier time-bounded acceptance of chromadb and
> ecdsa findings no longer applies. `.trivyignore.yaml` now has no vulnerability suppressions; the
> owner disposition is **BLOCK RELEASE — NO RISK ACCEPTANCE** until fixed dependency versions or
> verified dependency removal are in place and un-ignored scans pass. The detailed disposition is in
> `docs/assurance/DEPENDENCY_ADVISORY_REVIEW.md`. Historical measurements below are retained as
> evidence of the earlier decision, not as current permission to release.

Owner directive T1-11 (pip-audit first), the "dependency security pass" named as the next programme in
`docs/ai/MASTER_OUTSTANDING.md`. Branch `claude/brave-hamilton-f9ih9s`. Every count below was measured on
this branch on 2026-12-04; where a tool could not run, the cell says **UNMEASURED**, never 0.

## Summary

| | Before | After | What changed |
| --- | --- | --- | --- |
| `requirements.lock` (production pins, Docker image) | 7 entries / 5 ids / 2 pkgs, **0 with a fix** | unchanged | nothing to fix: chromadb x4 and ecdsa have no published fix |
| `requirements-ci.lock.txt` (hashed, every CI job) | 7 entries / 6 ids / 4 pkgs, **5 with a fix** | 2 entries / 1 id / 1 pkg (ecdsa, no fix) | dnspython, opentelemetry family, soupsieve |
| `uv.lock` (installed by nothing) | 33 entries / 11 pkgs | unchanged | **deleted 2026-12-04** (owner decision), see the end |
| npm `frontend/` | 14 (1 critical, 1 high, 12 moderate) | unchanged | **deferred**: cannot test under the disk floor |
| npm `dashboard/` | 9 (1 critical, 2 high, 6 moderate) | unchanged | deferred, same reason |
| npm `mobile-app/` | 14 (1 critical, 1 high, 12 moderate) | unchanged | deferred, same reason |
| Dependabot (default branch) | 167 open (11 critical, 74 high, 77 moderate, 5 low) | not re-read | 118 of 167 are **stale** (the lock is already at or past the fix) |

Commits (pushed, `git ls-remote` verified):

| Commit | Change |
| --- | --- |
| `5c8ab7d78` | dnspython 2.9.0 -> 2.9.2 in the CI lock; floor `>=2.9.2` in `requirements.txt` and `requirements-ci.txt` |
| `a4740847f` | 17 opentelemetry pins 1.45.1/0.66b1 -> 1.45.2/0.66b2 in the CI lock (the production lock's exact versions); floor api `>=1.45.2` in both manifests |
| `5b3daf743` | soupsieve 2.10 -> 4.0.1 in the CI lock where Python >= 3.11.5; the `requirements.txt` marker fixed from `python_version` to `python_full_version` |

The finding behind all three: **the production lock was already patched and the CI lock was not.** CI
installs `requirements-ci.lock.txt` with `--require-hashes`, so the suite was testing a dependency set
production does not ship, and the one file with hash pinning was the less secure of the two.

## How this was measured

```sh
# Python: pinned sets, no resolution (the way security-scan.yml audits requirements.lock)
pip-audit -r requirements.lock          --no-deps --disable-pip --vulnerability-service pypi -f json
pip-audit -r requirements-ci.lock.txt   --no-deps --disable-pip --vulnerability-service pypi -f json
# uv.lock: every [[package]] name==version exported (341 pins; 5 names carry two versions for
# different Pythons, audited as a second file), then the same command
# requirements-perception.txt + requirements-voice.txt: 3 exact pins, same command
# npm
cd frontend   && npm audit --package-lock-only --json
cd dashboard  && npm audit --package-lock-only --json
cd mobile-app && npm audit --package-lock-only --json
# Dependabot
gh api 'repos/HACKLOVE340/HOPEFX-AI-TRADING/dependabot/alerts?state=open&per_page=100' --paginate
```

pip-audit 2.10.1, PyPI advisory service; npm 10.9.9 against registry.npmjs.org. No package was skipped by
pip-audit (300, 246, 336 + 5 and 3 resolved). Dependabot's API answered this time (it returned 403 on
2026-11-19).

**Unmeasured:**

- `requirements.txt`, `requirements-ci.txt`, `requirements-dev.txt`, `requirements-cpu.txt`,
  `requirements-frameworks.txt`, `requirements-optional.txt` are **ranges** (4, 1, 2, 0, 0, 0 exact pins
  respectively). Auditing a range needs a full resolve-and-install (torch included), which does not
  fit the 4 GB disk floor here. `ci.yml`'s `pip-audit --requirement=requirements.txt` does exactly
  that on a runner; it has not run hosted (billing). The production image installs `requirements.txt`
  (Dockerfile line 93), not the lock, so **the image's actual versions are UNMEASURED**: the lock is the
  best evidence of what a resolve picks, and the floors below make the fixed versions the minimum.
- Python 3.11: every test run below was on 3.12.3. 3.11 is unmeasured.
- OSV (`api.osv.dev`) was not used; PyPI's feed is a lower bound.

## Python

### Fixed (one package or lockstep family per commit)

| Package | Locked (CI) | Fixed | Advisory | Severity | Reachable here | Where |
| --- | --- | --- | --- | --- | --- | --- |
| dnspython | 2.9.0 -> **2.9.2** | 2.9.2 | CVE-2026-128089 / GHSA-vvf4-9x63-8xvv | high | via email-validator (pydantic `EmailStr` in `auth/router.py`, `api/monetization.py`) | CI lock only; production lock already 2.9.2 |
| opentelemetry-api (+16 lockstep pins) | 1.45.1 -> **1.45.2** | 1.45.2 | CVE-2026-126360 / GHSA-mf5v-w3w3-f6cg | medium | `tracing/opentelemetry_setup.py`, `tracing/setup.py`, `api/tracing.py`, `ai/gateway/genai_semconv.py` | CI lock only; production lock already 1.45.2 |
| soupsieve | 2.10 -> **4.0.1** (Py >= 3.11.5) | 3.0.2 / 4.0.0 | CVE-2026-126190 (GHSA-mmhr-3c5m-f64f), CVE-2026-126191, CVE-2026-126193 | high | beautifulsoup4 via yfinance; no first-party `bs4` importer | CI lock only; production lock already 4.0.1 |

Method per commit: `uv pip compile requirements-ci.txt --universal --generate-hashes --python-version 3.11
--upgrade-package <pkg>` (the lock's own header command), constrained with `-c` to the production lock's
version where they differed, then only that package's block (pin + hashes) was spliced into the
existing lock, refusing any other pin change or a downgrade. A re-compile from the new
`requirements-ci.txt` reproduces every pin and hash exactly. `scripts/refresh_security_lock.py` was not
usable here: it reads single-line pins and refuses the hashed CI lock's `--hash` continuation lines;
`requirements.lock` needed no change. Run once against a copy of the pre-pass CI lock it answered
`REFUSED: Expected comma (within version specifier), semicolon (after version specifier) or end` at
`aiodns==4.0.4 \` and left the copy unchanged.

Tests, Python 3.12.3, targeted set (auth, email, monetization, JWT, tracing, GenAI spans, broker SDK
guards, news feed, lock/floor tests — 33 files before, 34 with the new test, 36 for the soupsieve step):

| State | Result |
| --- | --- |
| before any bump | 608 passed, 2 skipped |
| after dnspython | 608 passed + 8 new, 2 skipped |
| after opentelemetry | 608 passed + 16 new, 2 skipped |
| after soupsieve | 608 passed + 24 new (+15 from two yfinance/news files added for this step), 2 skipped |

No result changed, so no bump was reverted. After all three commits, every test that reads a
requirements or lock file (34 files: marker propagation, Gate K injections, supply chain, pyjwt pin,
soupsieve floor, lock installability, CI lock contract and others) was run at HEAD on 3.12: 1,104
passed, 4 skipped, 0 failed. The full suite was not run (it takes ~16 shards hosted).
`tests/unit/test_ci_lock_carries_published_security_fixes.py` failed on the pre-fix tree for each
package (CI lock pin and manifest floors) and passes after.

**Defect found on the way:** `requirements.txt` split the soupsieve floor on `python_version >= "3.11.5"`.
`python_version` is MAJOR.MINOR (`"3.11"`), so the marker was false on every 3.11.x and those installs
fell through to the `>=2.8.4` floor that admits 2.10. Now `python_full_version`.

### Deferred — no published fix

| Package | Locked | Advisory | Severity | Reachable here | Recommendation |
| --- | --- | --- | --- | --- | --- |
| chromadb | 1.5.9 (latest) | PYSEC-2026-311 (CVE-2026-45829), PYSEC-2026-3813 (CVE-2026-45830), PYSEC-2026-3814 (CVE-2026-45833), PYSEC-2026-3815 (CVE-2026-45831) | critical / high (server: pre-auth code injection, authz, cross-tenant) | **Runtime user, embedded only.** `research/vector_store.py:252` loads it with `importlib.import_module("chromadb")` and builds `chromadb.PersistentClient(path=...)` (line 254); `ml/signal_scorer.py`, `ml/rl_agent.py`, `ml/shared_serving.py` and `brain/llm_agent.py` import that module. A plain `import chromadb` grep finds none of this, which is how `DEPENDENCY_ADVISORY_REVIEW.md` came to say "no runtime importer" — that was wrong. No server, listener or tenant boundary is deployed, and `scripts/ci/gate_chroma_embedded_only.py` refuses HttpClient, `chroma run` and chroma services. `.trivyignore.yaml` cites line 242; the call is now at 252. | Owner decision: accept with the embedded-only reason (the gate is the control that keeps it true), with the line reference corrected. Removing the package would break `research/vector_store.py`, so it is not recommended without replacing that store. |
| ecdsa | 0.19.2 | PYSEC-2026-1325 (CVE-2024-23342, Minerva timing) | high | Transitive via `hdwallet`; JWT is HS256 (`auth/jwt.py`, `auth/service.py`); no first-party import. Whether hdwallet signs with ecdsa on a path an attacker can time is **not measured**. | Owner decision: accept with a dated reason, and have someone confirm hdwallet's use of ecdsa (derivation vs signing). Wontfix upstream; no version will appear. |

**`.trivyignore.yaml` acceptances for all of the above (and nltk, image-size) expire 2026-12-05 — tomorrow.**
After that the Trivy jobs fail by design. Extending them is a risk acceptance, so it was not done here:
owner decision. The nltk entry (CVE-2026-81726) is also stale in the other direction: the lock is at
nltk 3.10.4, the fixed release.

> **Decided and executed later on 2026-12-04** (owner decisions a, b, c of §A30): see
> [Owner decisions executed](#owner-decisions-executed-2026-12-04) at the end of this document. chromadb
> and ecdsa are accepted to **2027-02-02** with re-measured evidence; the nltk and image-size entries
> were **removed** because Trivy no longer reports them.

### uv.lock — deferred

`uv.lock` is installed by no workflow, Dockerfile or script (`docs/ai/SBOM.md`), yet it is where 148 of
the 167 Dependabot alerts point. Measured against the file as committed:

- 33 advisory entries over 11 packages are real: black 26.5.1, brotli 1.2.0, chromadb, dnspython 2.8.0,
  ecdsa, filelock 3.32.5 (fix 4.2.1, a major), msgpack 1.2.2, oauthlib 4.0.0, opentelemetry-api 1.44.0,
  setuptools 84.0.0, soupsieve 2.9.2.
- **118 Dependabot alerts on `uv.lock` are stale**: the file already holds the patched version (pillow
  13.0.0, PyJWT 2.15.1, nltk 3.10.4, aiohttp 3.14.5, urllib3 2.8.0, certifi 2026.10.19, ...), including
  8 of the 11 "critical". Dependabot has not closed them.
- Regenerating it was tried and not committed: `uv lock --upgrade-package ...` in a copy of the project
  dropped most packages, because `pyproject.toml` takes its dependencies dynamically from
  `requirements.txt` through setuptools, and the existing file is not reproducible by a plain
  `uv lock`. `AI_CONCERNS_AUDIT.md` also records unexplained rewrites of this file.

**Owner decision:** delete `uv.lock` (nothing installs it; it is the source of most of the alert banner),
or document the command that generates it and regenerate. Either clears the stale alerts.
**Decided 2026-12-04: deleted** (see [Owner decisions executed](#owner-decisions-executed-2026-12-04), d).

## Node

`npm audit --package-lock-only`, high and critical only (moderates are listed in the JSON):

| Tree | Package | Installed | Fixed | Advisory | Severity | dev / prod | Note |
| --- | --- | --- | --- | --- | --- | --- | --- |
| frontend | react-router (via react-router-dom ^7.18.2) | 7.18.2 | 7.18.5 | GHSA-2rq8-3rm6-2w8f (DoS), GHSA-qhgm-jj2j-75wj (prototype pollution, turbo-stream), GHSA-x8j4-g9rr-8j87 (ReDoS) + 3 moderate | high | **prod** (the shipped SPA) | patch release inside the existing `^7.18.2` range |
| frontend | cross-spawn | 7.0.6 | 7.1.0 | GHSA-ghv9-86vm-4v8m, GHSA-m6qr-m48x-3xhh | critical / high | dev | both Windows-only (batch-file / backslash injection) |
| dashboard | react-router | 7.18.2 | 7.18.5 | as above | high | prod | `dashboard/dist` is committed; a lock change does nothing until it is rebuilt |
| dashboard | ws | 8.21.0 | 8.23.0 | GHSA-37g9-w4hg-h9qr (pong memory DoS) | high | prod (declared) | no dashboard source imports `ws` |
| dashboard | cross-spawn | 7.0.6 | 7.1.0 | as above | critical / high | dev | Windows-only |
| mobile-app | cross-spawn | 7.0.6 | 7.1.0 | as above | critical / high | prod (Expo tooling) | runs on developer machines, Windows-only |
| mobile-app | ws | 7.5.13, 8.22.0 | 7.5.14, 8.23.0 | GHSA-37g9-w4hg-h9qr | high | prod (Metro / dev server) | |

**None was applied.** Every fix is a lockfile change, and verifying one needs `node_modules`
(`npm ci` + vitest + build). The machine sits at the 4 GB disk floor with no `node_modules` anywhere, so
the before/after test the rules require cannot be run; an untested router bump in the shipped SPA is
exactly what the rules forbid. Recommended next step, in order, each in its own commit with
`npm ci --legacy-peer-deps && npm run typecheck && npm run build && npm test` before and after:

1. `frontend`: `npm install react-router-dom@^7.18.5` (pulls react-router 7.18.5) — the only
   high-severity advisory in a shipped bundle.
2. `frontend`/`dashboard`/`mobile-app`: cross-spawn 7.1.0 through an `overrides` entry, following
   `frontend/vendor/braces/PATCH.md` practice, then `npm run security:patches`.
3. `dashboard`: decide whether the dashboard tree is still maintained (it serves the committed legacy
   bundle); if not, retire it rather than patch it.
4. `mobile-app`: ws 7.5.14 / 8.23.0 via overrides.

The moderates with only a major-version "fix" (vite-plugin-pwa 1.1.0 is a *downgrade* from 1.2.0; expo
52 is a downgrade from 53; babel-plugin-module-resolver 5.0.0 a downgrade) are not fixes — the same
shape as F244 — and are left as reported.

## Dependabot reconciliation

167 open alerts on the default branch (`main`), read through the API:

| Manifest | Alerts | Still vulnerable at this branch's pin | Stale (pin already fixed) |
| --- | --- | --- | --- |
| `uv.lock` | 148 | 30 | 118 |
| `requirements-ci.lock.txt` | 7 | 6 before this pass, **1 (ecdsa) after** | 1 |
| `frontend/package-lock.json` | 3 | 3 (moderate) | 0 |
| `dashboard/package-lock.json` | 3 | 3 (moderate) | 0 |
| `mobile-app/package-lock.json` | 6 | 6 (moderate/low) | 0 |

Two disagreements worth knowing: Dependabot shows **no** high/critical npm alert, while `npm audit` finds
react-router (high, prod), ws (high) and cross-spawn (critical) — the npm advisory DB is ahead of the
alert list; and almost all of Dependabot's "critical" count is stale `uv.lock` rows. The banner number
is therefore not a measure of this repository's exposure in either direction.

## Owner decisions needed

1. ~~`.trivyignore.yaml` expires 2026-12-05: extend (risk acceptance) or let Trivy go red.~~ Extended
   to 2027-02-02 (below).
2. ~~chromadb: accept with the embedded-only reason (runtime user `research/vector_store.py`; the
   embedded-only gate is the control), or replace that vector store. No fix is published.~~ Accepted
   after verification (below).
3. ~~ecdsa: accept with a dated reason; confirm hdwallet's use of it.~~ Confirmed (derivation only,
   coincurve for secp256k1, no signing) and accepted (below).
4. ~~`uv.lock`: delete or define its generator.~~ Deleted 2026-12-04 (below).
5. Approve the npm work above being done on a machine with room for `node_modules`. **`frontend`
   react-router done 2026-12-04** (below, e); `dashboard/` and `mobile-app/` (cross-spawn, ws, the
   dashboard react-router) remain.

## Owner decisions executed, 2026-12-04

The owner decided §A30 items a to e on 2026-12-04. What was done, with the evidence. Trivy here means
**trivy 0.69.3** (the version `security-scan.yml` pins), run locally with a freshly downloaded DB
(`mirror.gcr.io/aquasec/trivy-db:2`, 2026-12-04), `--scanners vuln --severity CRITICAL,HIGH`.

### a. `.trivyignore.yaml` (commit in the Task 2/3 row of `docs/ai/HANDOVER_2026-12-04.md`)

Un-ignored scan (`--ignorefile` pointing at an empty list) of the whole tree reported, by target:
`uv.lock` 14 (chromadb x4, ecdsa, and nine fixable: black, brotli, dnspython x2, filelock, msgpack,
oauthlib, soupsieve x2), `frontend/package-lock.json` 3 (react-router x3), `dashboard/package-lock.json` 4
(react-router x3, ws), `mobile-app/package-lock.json` 4 (cross-spawn x2, ws x2). The pinned scan of
`requirements.lock` (the `ci.yml` recipe) reported 5: chromadb x4 and ecdsa.

* **nltk CVE-2026-81726: removed.** No nltk finding in either scan. PyPI's advisory feed lists
  GHSA-8mgp-746c-j5xp as `fixed_in 3.10.4`, and `requirements.lock`, `requirements-ci.lock.txt` and
  `uv.lock` all pin `nltk==3.10.4`. The `requirements.txt` comment that said no patched release was
  marked is corrected in the same commit.
* **image-size CVE-2025-71329 / -71330: removed.** image-size is no longer in
  `mobile-app/package-lock.json` (or any lock), and neither scan reports it.
* **chromadb x4 and ecdsa: extended to 2027-02-02**, each with a re-measured statement and a dated
  re-review note in the file. No other entry was added.
* With the new file, the pinned scan exits **0** (it exits 1 without the file). The whole-tree scan still
  exits 1 on the npm trees and `uv.lock`; see d and e.

### b. chromadb, verified embedded-only

`research/vector_store.py`, `MarketVectorStore._ensure_connected`: `importlib.import_module("chromadb")`
(line 252), `chromadb.PersistentClient(path=self.persist_dir)` (line 254). It is the only module that
names chromadb at runtime (grep of every `.py` outside `tests/`: that file, the gate script and
`scripts/correction_register.py`); four modules reach it through that module. No `HttpClient` /
`AsyncHttpClient`, `chroma run`, chroma image or `CHROMA_SERVER_*` in `docker-compose*.yml`,
`deployments/` (compose, k8s, Caddyfile) or any Dockerfile; `python scripts/ci/gate_chroma_embedded_only.py`
prints `PASS — embedded client only (4026 files scanned)`. Nothing exposes it as a server, so the
acceptance holds; the gate is the control that keeps it true.

### c. ecdsa, verified not on a signing path

* No first-party import of `ecdsa`; both locks say `# via hdwallet` only.
* hdwallet 3.6.1 (read from the wheel): ecdsa is imported by its SLIP10 curve classes (nist256p1, and
  secp256k1's optional `ecdsa` backend). The secp256k1 backend defaults to **coincurve**
  (`SLIP10_SECP256K1_CONST.USE = 'coincurve'`; `coincurve==20.0.0` is in both locks). None of hdwallet's
  `eccs` classes defines a `sign` method.
* `payments/crypto/address_generator.py` derives BTC/ETH/Tron receive addresses from the platform
  mnemonic: real key material, but **derivation, not signing**. Minerva leaks the signing nonce, so with
  no signature there is nothing to time.
* The only transaction signer, `payments/crypto/bitcoin.py::_broadcast_via_blockcypher`, signs inside the
  `blockcypher` package, which no requirements file or lock installs. If it is ever added, re-review.
* JWT: PyJWT HS256 (`auth/jwt.py`, `auth/service.py`); `payments/crypto/bitcoin.py` signs an RS256 token
  with PyJWT over `cryptography`. Neither uses ecdsa. (`python-jose`, named in the old acceptance, was
  removed earlier and replaced by PyJWT.)

The evidence supports a dated acceptance; it was given to 2027-02-02.

### d. `uv.lock` deleted

* **No reader, measured.** `grep` of the whole tree for `uv.lock`, `uv sync|run|lock|export`,
  `astral-sh/setup-uv` and `[tool.uv]`: no workflow, Dependabot update entry (`.github/dependabot.yml` lists `pip`,
  `github-actions`, `docker` and `npm`, no `uv`), pre-commit hook, Dockerfile, compose file, deployment script,
  `pyproject.toml` (no `[tool.uv]`; dependencies are dynamic from `requirements.txt`) or `scripts/` file
  reads it. No Renovate config exists. The only hits are prose (`ci.yml` comment, audit notes, this
  document) and `requirements-ci.lock.txt`'s header, which names `uv pip compile` (that reads a
  requirements file, not `uv.lock`). No test read its content. The one consumer was GitHub's dependency
  graph, which is where the 148 `uv.lock` alerts came from; removing those rows is the point.
* **The F221 concern does not apply now.** `docs/audit/CODE_READING_FINDINGS.md` warned that deleting it
  would hide the chromadb/ecdsa findings, because at the time Trivy could read no other lock. `ci.yml`
  has since fed `requirements.lock` to Trivy, and on 2026-12-04 that pinned scan reported exactly
  chromadb x4 and ecdsa (the 9 fixable rows were `uv.lock`-only: the installed locks are already past
  them). With `uv.lock` removed, the whole-tree scan with the acceptance file reports only the npm trees.
* Deleted file sha256 `c6367bd36355c64c35673f3ae133ef4516b1db4517d0032616e6a0dcbc303716` (6,019 lines);
  it stays in git history. `.gitignore` now ignores `/uv.lock`, because `uv run` recreates it.
* Guard: `tests/unit/test_uv_lock_has_no_reader.py`, 5 tests. The "not tracked" and ".gitignore" tests
  failed before the deletion (measured); the reader scan passes, asserts it saw `ci.yml`,
  `dependabot.yml`, `.pre-commit-config.yaml`, `pyproject.toml`, `scripts/` and a Dockerfile, and was shown
  to fail when `uv sync --frozen` was appended to `ci.yml`.
* The Dependabot alert count is **not re-read** here (no API call made); it should drop by the
  `uv.lock` rows once GitHub re-scans the default branch, which happens only when this branch merges.

### e. `frontend/` react-router 7.18.2 -> 7.18.5

* `frontend/package.json`: `react-router-dom` `^7.18.2` -> `^7.18.5`; `react-router-dom@7.18.5` depends on
  `react-router` exactly `7.18.5`, so the two move in lockstep. `react-router` is not a direct dependency.
* Lock produced with `npm install react-router-dom@7.18.5 --package-lock-only --legacy-peer-deps
  --ignore-scripts` (the Dockerfile's flag). npm also moved `set-cookie-parser` 2.7.2 -> 2.7.3 (a dependency
  of react-router only, `^2.6.0` satisfied by both); that entry was put back to the locked 2.7.2 so only the
  two router packages change. `git diff` of `frontend/package-lock.json`: 4 hunks, 8 lines (the root spec,
  and version/resolved/integrity of the two packages, plus react-router-dom's dependency pin).
  `npm ls --package-lock-only` resolves `react-router-dom@7.18.5 -> react-router@7.18.5 -> set-cookie-parser@2.7.2`.
* `npm audit --package-lock-only`: before 14 (1 critical, 1 high, 12 moderate), after 12 (1 critical,
  0 high, 11 moderate). The remaining critical is `cross-spawn` (dev tooling, Windows-only per the table
  above). Trivy listed `7.18.5` as the fixed version for the three HIGH react-router CVEs
  (CVE-2026-139995/-139996/-139998); Trivy itself was **not re-run** after the bump (its 1.8 GB DB was
  deleted to stay above the 4 GB disk floor): UNMEASURED.
* Run on 2026-12-04 after `npm ci --legacy-peer-deps --prefer-offline` (788 packages, 585 MB, removed
  afterwards), Node 22.23.4 / npm 10.9.9:
  `npm run typecheck` exit 0; `npx vitest run` **388 files, 5,391 passed, 8 todo, 0 failed**;
  `npm run build` exit 0 (output in `static/`, gitignored, removed); `npm run security:patches` 4 files,
  787 passed. Frontend ratchets: colour, size, emoji and page-shell `--check` exit 0;
  `frontend_light_palette_ratchet.py --check` exit 1, **pre-existing** (handover section 7 item 2 records it
  red at `36a512c7c`; this change touches no `.tsx`). The `frontend-build` CI job and hosted CI: UNMEASURED.
* Not touched, as instructed: `dashboard/` (also on react-router 7.18.2, plus ws) and `mobile-app/`
  (cross-spawn, ws). The whole-tree Trivy scan stays red until those are done.
