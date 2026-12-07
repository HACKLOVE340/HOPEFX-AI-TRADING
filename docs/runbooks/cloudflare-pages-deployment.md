# Cloudflare Pages — build configuration for the HOPEFX frontend

The repository contains **no deployment configuration at all** — no `wrangler.toml`,
no `_headers`, no `_redirects`, no `netlify.toml`, no `vercel.json` — so a
Cloudflare Pages project linked to this repository has been built with
guesswork. This file removes the guesswork.

## Root cause of the build failure — established, not guessed

Measured in this sandbox on 2026-11-14:

| check | result |
|---|---|
| `npx tsc --noEmit` in `frontend/` | **clean**, no output |
| `npm run build` in `frontend/` | **succeeded** — `✓ built in 7.14s`, PWA precache 115 entries |
| output directory | `frontend/vite.config.ts` → `outDir: '../static'` |
| `static/` in git? | **NO** — `.gitignore:32` ignores `static/`, `git ls-files static/` returns 0 |
| committed static assets ever? | **never** — `git log -- static/` has no commits |
| output size | 6.7 MB, 114 files, largest 1.5 MB — all far inside Pages' 25 MB/file and 20,000-file limits |

So the source builds. The failure is **not** a type error, a missing dependency,
or a size limit. It is configuration:

1. **The serving directory does not exist in the checkout.** Pages builds the
   repository, then publishes a directory. `static/` is a *build artifact* that
   `.gitignore` deliberately keeps out, so unless the build command is run with
   the right working directory, the publish directory is empty. An empty publish
   directory is reported as a failed deployment with a message that names
   neither the directory nor the reason.
2. **The build command almost certainly ran at the repo root.** There is no
   root `package.json`; the frontend lives in `frontend/`. A default Pages
   configuration (`npm run build`, publish `.`) therefore either fails outright
   on a missing `package.json` or runs nothing and publishes the repository root
   — which has no `index.html`.
3. **Node version.** This sandbox has Node 22 and the build passes on it; CI pins
   Node 20 everywhere and also passes. A Pages default that pins Node 18 would be
   a plausible third cause and is worth ruling out first if the two above do not
   explain the log.

I could not read the actual build log: this sandbox reaches only GitHub, PyPI and
npm, and the Cloudflare API is not among them. Everything above is inferred from
measured local behaviour plus the repository's own configuration, and it is
marked as such. **The one thing that would settle it is the first 50 lines of the
Pages build log** — specifically the detected framework, the build command, and
the publish directory.

## Configure the Pages project

| setting | value |
|---|---|
| Root directory | `frontend` |
| Build command | `npm ci && npm run build` |
| Build output directory | `../static` |
| Node version | `20` (env var `NODE_VERSION=20`) |

`../static` is not a typo: `vite.config.ts` sets `outDir: '../static'`, so the
output lands *outside* the root directory Pages starts in. A Pages project that
forbids writing outside its root will fail here, and that is the most likely
single cause of a "build succeeded, publish failed" log. If the root directory is
set to `frontend`, the publish path is `../static`.

## If Pages insists on the repository root

Set the build command to run in the subdirectory and copy the output in:

```
cd frontend && npm ci && npm run build && cp -r ../static ./static
```

with publish directory `static`. This is uglier and doubles the artifact, but it
keeps everything inside the project root, which some Pages configurations
require.

## What this repository should NOT do

**Do not un-ignore `static/` and commit the build output.** It would make the
deployment appear to work while making every frontend change produce a 6.7 MB
binary diff, and a stale `static/` would then be served silently whenever the
build step was skipped. The ignore rule is correct; the deployment config was
missing.

## Verifying a fix without the Cloudflare console

The two failures above are reproducible locally, which is the point of writing
them down:

```bash
# 1. Does the source build? (it does)
cd frontend && npx tsc --noEmit && npm run build

# 2. Does the publish directory exist after a build from a clean checkout?
git clean -xdf static >/dev/null 2>&1; cd frontend && npm run build
test -f ../static/index.html && echo "publishable" || echo "EMPTY — this is the failure"
```
