# Dependency Security — Status & Accepted Risk

Record of the Dependabot remediation pass and the one **deliberately accepted**
advisory, so the decision is documented and auditable rather than silently
ignored. Update this file whenever the dependency posture changes.

_Last updated: 2026-10-28._

---

## Fixed

### Python (`requirements.txt`, `requirements-ci.txt`)
| Package | Was | Now | Advisory |
|---------|-----|-----|----------|
| PyJWT | 2.12.0 | **2.13.0** | JWK public key accepted as HMAC secret → HS256 token forgery; empty-key signing now rejected |
| cryptography | 46.0.7 | **>=47.0.0** | Vulnerable OpenSSL bundled in wheels through 46.0.7 |
| starlette | 0.40.x cap | **>=1.3.1** | Host-header path poisoning; UNC StaticFiles SSRF; `form()` request-limit DoS |
| fastapi | >=0.115 | **>=0.136** | Floor raised so it resolves with the patched starlette 1.3.x line |
| aiohttp | <3.14 (capped) | **>=3.14.1** | websocket-frame memory bypass, C-parser `max_line_size`, pipelined-request queue, compressed-body `client_max_size`, cross-origin redirect cookie/digest, deserialization, + Low: TLS hostname override, mid-body payload close, host-only cookie persistence |

The aiohttp cap was only there because the test mock library **aioresponses
0.7.9** breaks on aiohttp 3.14 (`ClientResponse` missing `stream_writer`). It was
removed and replaced with an in-repo, version-agnostic shim
(`tests/support/aioresponses_shim.py`).

### Frontend (`frontend/`)
| Package | Fix | Advisory |
|---------|-----|----------|
| vite | 8.0.13 → **8.1.0** | `server.fs.deny` bypass on Windows alternate paths |
| undici (transitive) | `npm audit fix` | TLS validation bypass / SOCKS5 cross-origin / WebSocket DoS |
| form-data (transitive) | `npm audit fix` | CRLF injection via unescaped multipart field names |

`frontend` npm audit: **0 vulnerabilities**.

### Mobile (`mobile-app/`)
| Package | Fix | Advisory |
|---------|-----|----------|
| form-data | lockfile bump | CRLF injection |
| ws | lockfile bump | memory-exhaustion DoS |
| uuid | override `>=11.1.1 <12` | missing buffer bounds check in v3/v5/v6 (consumer `xcode` uses `uuid.v4()`, verified present) |
| @tootallnate/once | override `>=2.0.1 <3` | incorrect control-flow scoping (consumer `http-proxy-agent@4` imports via `__importDefault().default`, compatible) |

`mobile-app` npm audit (measured 2026-10-28, after the SDK 57 migration below): **0 critical, 0 high, 0 moderate, 14 low**. The js-yaml advisory is no longer reported.

---

> **Update 2026-11-30:** the Dependabot alert list is now readable (REST `gh api .../dependabot/alerts`): 165 open (11 critical, 74 high, 75 medium, 5 low). 66 critical/high describe versions `main` no longer pins (GitHub's graph is frozen at the pre-`67fac37a8` `uv.lock`); `requirements.lock` audits as 0 blocking, with chromadb (4) and ecdsa (1) remaining unfixed upstream. Triage and reachability: [`docs/audit/evidence/dependency-triage-2026-11-30.md`](audit/evidence/dependency-triage-2026-11-30.md).

## Pass of 2026-10-28 (audit of `requirements*.lock`, `package-lock.json`)

Audited with `pip-audit --no-deps --disable-pip` against the pinned lock files,
and with `npm audit` in each Node project. GitHub's Dependabot alerts endpoint
returned 403 to this integration, so these tools are the source of truth here.

### Fixed

| Ecosystem | Package | Was | Now | Advisory |
|-----------|---------|-----|-----|----------|
| Python (runtime) | opentelemetry-api (+ SDK, exporters, instrumentation) | 1.44.0 | **1.45.1** (instrumentation 0.66b1) | CVE-2026-114603 |
| Python (runtime) | msgpack | 1.2.2 | **1.2.4** (floor `>=1.2.3`) | CVE-2026-114613 |
| Python (runtime) | brotli | 1.2.0 | **1.2.1** (floor) | PYSEC-2026-4322, GHSA-9v8h-qqgm-4m35 |
| Python (runtime) | dnspython | 2.8.0 | **2.9.0** (floor) | CVE-2026-114605 |
| Python (runtime) | filelock | 4.0.1 | **4.2.4** (floor `>=4.2.1`) | CVE-2026-112940, CVE-2026-112913, CVE-2026-112907 |
| Python (CI/dev) | pylint | 3.3.9 | **4.1.3** (`>=4.0.9,<5`) | CVE-2026-114608 |
| Node (`mobile-app`) | zod (via `@expo/cli`) | 3.25.76 | **4.6.7** (npm `overrides`, `>=4.6.6`) | GHSA-mrhx-c7xc-m3w5 |

Verification for each:

- Lock files regenerated with `uv` against the existing pins, changing only the
  packages above and the packages they require. `requirements.lock` keeps its
  sys_platform markers and passes `scripts/lock_marker_propagation.py --check`.
- `pylint` 4.1.3 still reports W1300 (`bad-format-string-key`); the CI gate
  command was run unchanged on the codebase (rated 10.00) and on a probe file
  that the rule flags. The CI pin in `.github/workflows/ci.yml` was raised to
  match.
- `mobile-app`: `tsc --noEmit` clean, Jest 30/30, `expo config` runs.
- `safety` was removed from `requirements-dev.txt`. It was not invoked by any
  script or workflow (CI audits with `pip-audit`), and its newest release
  (3.8.1) caps `filelock` below 4.0, which blocked the `filelock` fix.

### Accepted: no patched release exists

| Package | Advisory | Where it is reached | Why accepted |
|---------|----------|---------------------|--------------|
| deepmerge 4.3.1 (`<=4.3.1`) | GHSA-gcqx-w48m-w2h4, prototype poisoning in `mergeObject()` | `frontend`: `vite-plugin-pwa` → `workbox-build` → `@rollup/plugin-node-resolve` (build time). `mobile-app`: `@expo/config` (CLI tooling) and Jest. Not in the shipped bundle. | No version after 4.3.1 is published on the registry (`npm view deepmerge versions`). Nothing in the app calls `mergeObject()` on untrusted input. Re-check on each dependency pass. |
| zod 3.x (Expo SDK 55 pins `^3.25.76`) | covered by the zod fix above | `@expo/cli` | Resolved by the override. SDK 57 still pins zod 3, so an Expo upgrade alone does not fix it. |
| `dashboard` (dev/build chain): deepmerge (`>=4.2.0`), `workbox-build`, `@rollup/plugin-node-resolve`, `vite-plugin-pwa` (`>=0.3.0`) | GHSA-gcqx-w48m-w2h4 and the related `vite-plugin-pwa` advisories, all rated low | Build-time PWA tooling only. `npm audit --json` reports 4 low and 0 at higher severity. The reported fix is `vite-plugin-pwa@0.2.1`, a semver-major downgrade, so it is not applied. The dashboard bundle has no deepmerge code (checked by grep on `dashboard/dist`). | No patched deepmerge exists. The reported fix is a major downgrade of the PWA plugin, and the dependency is build-time only. |

### Expo SDK migration: applied in code, device gate open

`mobile-app` is on Expo SDK 57.0.31 (React Native 0.86.3, React 19.2.3,
jest-expo 57.0.6). The move went to SDK 57, not the SDK 56 the runbook first
named, because SDK 56.0.24 bundles a Hermes V1 build with a known memory
regression, and `expo-doctor` names SDK 57.0.9 or later as the fix.

Measured 2026-10-28, from a clean `npm ci` on the new lockfile:
`tsc --noEmit` 0 errors; Jest 30/30; `expo config` rc 0; `npm audit` 0 critical,
0 high, 0 moderate, 14 low. `expo-doctor` 19/21: the two failures need
`api.expo.dev` or the React Native Directory, and this sandbox cannot reach
either.

Not measured: the app building and booting on iOS or Android, and the core
flows on device. That is gate 3 of `docs/MOBILE_UPGRADE.md`, and nothing here
substitutes for it. Behaviour changes to check on device: `StatusBar` no longer
takes `backgroundColor` or `translucent` (removed from the SDK 57 type, which is
edge-to-edge by default), `@react-native-community/netinfo` moved 11 → 12, and
`react-native-reanimated` moved 4.2 → 4.5.

The zod override still covers the `@expo/cli` advisory. SDK 57 still pins zod 3,
so the override stays.

---

## Accepted (won't-fix, documented) — `js-yaml` in `mobile-app`

**Advisory:** js-yaml quadratic-complexity DoS in merge-key handling
(GHSA-h67p-54hq-rp68). **Severity:** Moderate.

**Why it is not fixed:** it is **structurally locked by react-native 0.74**. The
Metro bundler and RN CLI pull `cosmiconfig@5.2.1`, which depends on
`js-yaml@^3.13.1` and calls `yaml.safeLoad()` — an API that js-yaml 4+ **removed**
(it now throws). Verified directly:

- `node_modules/cosmiconfig/dist/loaders.js:23` → `yaml.safeLoad(content, …)`
- `cosmiconfig@5.2.1` `dependencies.js-yaml === "^3.13.1"`
- forcing js-yaml ≥4 across the tree throws inside Metro config loading → the
  mobile build breaks.

Forcing `cosmiconfig` up instead **also breaks the build** — confirmed by
reading both consumers (not just "risks"):

- `@react-native-community/cli-config@13` → `cosmiconfig('react-native', …).searchSync(…)`.
  cosmiconfig 6+ removed the synchronous `.searchSync` (it moved to a separate
  `cosmiconfigSync()` factory), so a bump makes `explorer.searchSync` undefined.
- `metro-config@0.80` → uses the `cosmiconfig.loadJson` / `cosmiconfig.loadYaml`
  static loaders, which were removed in cosmiconfig 7+.

So js-yaml here is **doubly locked**: can't raise js-yaml (cosmiconfig@5 needs
the removed `safeLoad`), can't raise cosmiconfig (the RN consumers need its v5
API). Neither fix can be verified without a mobile build (simulator/device),
which this environment lacks. (A `patch-package` patch of cosmiconfig@5's
`safeLoad`→`load` plus a js-yaml 4.2.0 override is the only in-place option, but
it is disproportionate, unverifiable here, and adds a postinstall maintenance
burden for a non-exploitable advisory — see risk assessment.)

The advisory itself (GHSA-h67p-54hq-rp68): quadratic CPU blow-up in js-yaml
merge-key handling when an alias is repeated many times in a `<<:` sequence on
**untrusted** YAML; fixed in js-yaml **4.2.0** (already applied to our 4.x
consumers via the `js-yaml` override). The only residual copy is the 3.14.x one
pinned by cosmiconfig@5.

**Risk assessment:** **low/practically nil.** The vulnerable path is a
**build-time** YAML config loader operating on **local, trusted** config files,
not a runtime or network-facing surface. Exploitation would require an attacker
who already controls the build machine's config.

**Resolved (2026-10-28):** the Expo SDK 57 migration above brings
`@react-native-community/cli@20` → `cosmiconfig@9` → js-yaml 4. `npm audit` on
`mobile-app` no longer reports js-yaml. The device gate in that section still
applies to this change.

**Recommended Dependabot action:** dismiss alert #208 as
*"won't fix — toolchain-locked; build-time/local-config only; tracked under RN
upgrade."*
