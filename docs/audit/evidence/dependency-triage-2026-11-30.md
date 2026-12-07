> **Status note (2026-12-06):** this is the alert-by-alert table from the 2026-11-30 triage. It is
> superseded in part by `docs/audit/DEPENDENCY_SECURITY_2026-12-04.md`, which carries the owner decisions
> executed on 2026-12-04, and `uv.lock`, the file most rows name, has since been deleted. Kept as evidence.

# Dependency vulnerability triage — 2026-11-30

Snapshot, measured 2026-11-30 on branch `claude/dep-security` (from
`claude/brave-hamilton-f9ih9s` at `c930efdb6`). Owner-approved task.

## Sources

* GitHub Dependabot, `gh api repos/HACKLOVE340/HOPEFX-AI-TRADING/dependabot/alerts?state=open --paginate` (REST): **165 open** — 11 critical, 74 high, 75 medium, 5 low. 155 pip (154 `uv.lock`, the rest `requirements-ci.lock.txt`), 10 npm.
* `pip-audit` (via `uv tool run`) on the 300 pins of `requirements.lock`, `--no-deps --disable-pip`, then `scripts/ci/gate_dependency_audit_report.py --kind pypi`: 0 skipped, **0 blocking, 5 remaining**, all with no published fix (chromadb x4, ecdsa x1).
* `npm audit --package-lock-only` in `frontend/`, then the same gate with `--lock frontend/package-lock.json`: 10 moderate, 0 high, 0 critical, **0 blocking**. `dashboard/` and `mobile-app/` were not audited locally.

## Finding 1 — 66 critical/high alerts describe versions no branch ships

GitHub's dependency graph (`/dependency-graph/sbom`) still records pillow 12.3.0, pyjwt 2.13.0, aiohttp 3.14.3, urllib3 2.7.0 and nltk 3.10.3. Those are exactly the versions in `uv.lock` **before** `67fac37a8` (2026-10-22, on `main`), which already pins pillow 13.0.0, pyjwt 2.15.1, aiohttp 3.14.5, urllib3 2.8.0 and nltk 3.10.4. The graph is frozen at the earlier `uv.lock`, so 8 critical and 58 high alerts stay open against versions `main`, this branch and `requirements.lock` do not contain. Nothing committed here will close them: they close only when GitHub re-scans `main` after a push. They are **not dismissed**.

## Finding 2 — production pins (`requirements.lock`) carry only unfixed advisories

| Package | Advisories | Latest on PyPI (checked 2026-11-30) | Reaches production | Vulnerable path reached? |
|---|---|---|---|---|
| chromadb 1.5.9 | GHSA-f4j7-r4q5-qw2c (crit, pre-auth RCE via `trust_remote_code` on the HTTP server's collections endpoint), GHSA-36p7-vc44-83pf (crit, authenticated variant), GHSA-2wm9-hf6c-p5cr (high, cross-tenant authz), GHSA-xph7-9rjv-w5fr (high, SimpleRBAC scope) | 1.5.9 — no fix | Yes: `requirements.txt:99` (`chromadb>=0.4.0`), installed in the image | **Not reached.** All four are in the Chroma HTTP server. The only use is embedded `chromadb.PersistentClient(path=...)` at `research/vector_store.py:254`. No `HttpClient`, no `chroma run`, no chroma service in any compose/k8s file. |
| ecdsa 0.19.2 | GHSA-wj6h-64fc-37mp (high, Minerva timing on P-256 signing/keygen) | 0.19.2 — upstream "no planned fix" | Yes: transitive via `hdwallet` (`requirements.txt:74`, not on Windows) | **Not reached on signing.** hdwallet's secp256k1 backend defaults to `coincurve` (`hdwallet/consts.py:100`, `USE = "coincurve"`); ecdsa supplies the generator constant and the nist256p1 curve. HOPEFX derives BTC (secp256k1) deposit addresses (`payments/crypto/bitcoin.py:42`) and signs nothing with ecdsa. |

`.trivyignore.yaml` already records these with the same reasoning. Its ecdsa statement names `python-jose` for JWT, which was replaced by PyJWT (`requirements.txt:256`); that wording is stale and was not changed here.

**The image is not built from the lock.** `Dockerfile:93` runs `pip install -r requirements.txt` (ranges). The audit above certifies `requirements.lock`, not what a fresh image build resolves on the day. The floors in `requirements.txt` cover every fixed advisory below.

## Finding 3 — the dev and CI locks had drifted below production's security floors

`uv.lock` (from `pyproject.toml`) and `requirements-ci.lock.txt` (from `requirements-ci.txt`) are separate resolutions. Before this run they pinned versions below floors that `requirements.txt` states with an advisory id: uv.lock brotli 1.2.0, dnspython 2.8.0, filelock 3.32.5, msgpack 1.2.2, oauthlib 4.0.0, opentelemetry-api 1.44.0 (plus black 26.5.1, setuptools 84.0.0, soupsieve 2.9.2); CI lock dnspython 2.9.0, oauthlib 4.0.0, soupsieve 2.10, opentelemetry-api 1.45.1. Dev/CI only, not production. Fixed this run:

* `requirements-ci.lock.txt`: `uv pip compile requirements-ci.txt --universal --generate-hashes --python-version 3.11 --upgrade-package {dnspython,oauthlib,soupsieve,opentelemetry-api}`. To keep the diff to the changed packages, only their pin+hash lines were spliced into the existing file (uv 0.11.32 otherwise rewrites every `# via` comment). dnspython 2.9.2, oauthlib 4.0.1, soupsieve 4.1.3 (Python >= 3.11.5; 2.10 kept for < 3.11.5, which `requirements.txt:330` allows because no fixed soupsieve installs there), and the opentelemetry family 1.45.2 / 0.66b2 in lockstep. Verified with `uv pip install --dry-run --require-hashes`.
* `uv.lock`: `uv lock --upgrade-package` for the nine packages. `uv lock --check` failed **before** this run: the lock had not been regenerated since `pyproject.toml` gained `pgserver==0.1.4` and `redislite==6.2.912183` (`4ff88e214`, 2026-11-19), so the same run adds those and their dependencies (fasteners, nvidia-ml-py) and the two new opentelemetry exporter packages 1.45.2 requires. No package was downgraded.
* `scripts/refresh_security_lock.py` was not used: it applies a delta to the `name==version` `requirements.lock`, which needed no change.
* Guard: `tests/unit/test_dev_locks_honour_security_floors.py` — every pin in both locks satisfies the `requirements.txt` lines of any package that names a CVE/GHSA/PYSEC. 2 of 3 tests fail on the pre-fix locks, all pass after.

## Counts (all 165 open alerts)

| Severity | Already fixed on main (graph stale) | Fixed this run (dev/CI lock) | Deferred: no fix exists | Not measured here |
|---|---:|---:|---:|---:|
| critical | 8 | 1 | 2 | 0 |
| high | 58 | 12 | 4 | 0 |
| medium | 51 | 15 | 0 | 9 (npm) |
| low | 1 | 3 | 0 | 1 (npm) |

"Fixed this run" means the lock on this branch now pins a patched version; the GitHub alert stays open until `main` is re-scanned. The 10 npm alerts (node-forge, minimatch, glob in `mobile-app/`, `dashboard/`, `frontend/`) are medium/low and outside this task's critical/high scope; `frontend/` audits as 10 moderate, 0 blocking.

## Critical and high alerts

Version columns are the values **before** this run.

| # | Sev | Package | Manifest | Advisory | Vulnerable | Fixed | requirements.lock | CI lock | uv.lock | Class |
|---|---|---|---|---|---|---|---|---|---|---|
| 608 | critical | brotli | uv.lock | GHSA-9v8h-qqgm-4m35 | `>= 1.0.3, < 1.2.1` | 1.2.1 | 1.2.1 | - | 1.2.0 | fixed-this-run |
| 625 | critical | certifi | uv.lock | GHSA-6q48-6c7w-9gw2 | `>= 2019.03.09, < 2026.10.18` | 2026.10.18 | 2026.10.23 | 2026.10.23 | 2026.10.19 | already-fixed-graph-stale |
| 381 | critical | chromadb | uv.lock | GHSA-f4j7-r4q5-qw2c | `>= 1.0.0, <= 1.5.9` | none | 1.5.9 | - | 1.5.9 | deferred-nofix |
| 384 | critical | chromadb | uv.lock | GHSA-36p7-vc44-83pf | `>= 0.4.17, <= 1.5.9` | none | 1.5.9 | - | 1.5.9 | deferred-nofix |
| 720 | critical | nltk | uv.lock | GHSA-x8q7-6c7m-52gw | `>= 3.10.3, < 3.10.4` | 3.10.4 | 3.10.4 | 3.10.4 | 3.10.4 | already-fixed-graph-stale |
| 551 | critical | pillow | uv.lock | GHSA-8g5g-8vmr-9782 | `<= 12.3.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 560 | critical | pillow | uv.lock | GHSA-w889-685w-c8fh | `>= 2.6.0, < 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 577 | critical | pillow | uv.lock | GHSA-332p-7hrc-92wf | `>= 2.0.0, < 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 583 | critical | pillow | uv.lock | GHSA-v9pv-5gc8-w2m6 | `>= 11.0.0, < 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 611 | critical | pillow | uv.lock | GHSA-5x8w-8jj5-q52h | `<= 12.3.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 495 | critical | pyjwt | uv.lock | GHSA-ffc3-869f-jxw9 | `<= 2.13.0` | 2.14.0 | 2.15.1 | 2.15.1 | 2.15.1 | already-fixed-graph-stale |
| 522 | high | aiohttp | uv.lock | GHSA-5wr8-gcqf-gqf3 | `<= 3.14.3` | 3.14.4 | 3.14.5 | 3.14.5 | 3.14.5 | already-fixed-graph-stale |
| 523 | high | aiohttp | uv.lock | GHSA-2g87-pp6c-29x5 | `<= 3.14.3` | 3.14.4 | 3.14.5 | 3.14.5 | 3.14.5 | already-fixed-graph-stale |
| 540 | high | aiohttp | uv.lock | GHSA-9xw5-w5jj-pvcg | `>= 2.0.0, < 3.14.4` | 3.14.4 | 3.14.5 | 3.14.5 | 3.14.5 | already-fixed-graph-stale |
| 694 | high | aiohttp | uv.lock | GHSA-5rmc-48h2-hvcm | `<= 3.14.3` | 3.14.4 | 3.14.5 | 3.14.5 | 3.14.5 | already-fixed-graph-stale |
| 695 | high | aiohttp | uv.lock | GHSA-h4cc-hm5h-fmm9 | `<= 3.14.3` | 3.14.4 | 3.14.5 | 3.14.5 | 3.14.5 | already-fixed-graph-stale |
| 696 | high | aiohttp | uv.lock | GHSA-28qf-cpwq-vmc2 | `<= 3.14.3` | 3.14.4 | 3.14.5 | 3.14.5 | 3.14.5 | already-fixed-graph-stale |
| 697 | high | aiohttp | uv.lock | GHSA-pw86-h8fm-j323 | `<= 3.14.3` | 3.14.4 | 3.14.5 | 3.14.5 | 3.14.5 | already-fixed-graph-stale |
| 698 | high | aiohttp | uv.lock | GHSA-3rp8-rxj8-mvjw | `<= 3.14.3` | 3.14.4 | 3.14.5 | 3.14.5 | 3.14.5 | already-fixed-graph-stale |
| 699 | high | aiohttp | uv.lock | GHSA-24c4-3p7v-29cm | `<= 3.14.3` | 3.14.4 | 3.14.5 | 3.14.5 | 3.14.5 | already-fixed-graph-stale |
| 700 | high | aiohttp | uv.lock | GHSA-xgw8-8ccx-rmqh | `<= 3.14.3` | 3.14.4 | 3.14.5 | 3.14.5 | 3.14.5 | already-fixed-graph-stale |
| 702 | high | aiohttp | uv.lock | GHSA-jm3w-gw2p-xjfj | `<= 3.14.3` | 3.14.4 | 3.14.5 | 3.14.5 | 3.14.5 | already-fixed-graph-stale |
| 590 | high | black | uv.lock | GHSA-cg8m-r9f2-5wm2 | `< 26.10.1` | 26.10.1 | - | - | 26.5.1 | fixed-this-run |
| 382 | high | chromadb | uv.lock | GHSA-2wm9-hf6c-p5cr | `>= 0.4.17, <= 1.5.9` | none | 1.5.9 | - | 1.5.9 | deferred-nofix |
| 383 | high | chromadb | uv.lock | GHSA-xph7-9rjv-w5fr | `>= 0.5.0, <= 1.5.9` | none | 1.5.9 | - | 1.5.9 | deferred-nofix |
| 629 | high | dnspython | uv.lock | GHSA-45c3-73f7-pv4m | `< 2.9.0` | 2.9.0 | 2.9.2 | 2.9.0 | 2.8.0 | fixed-this-run |
| 682 | high | dnspython | requirements-ci.lock.txt | GHSA-vvf4-9x63-8xvv | `< 2.9.2` | 2.9.2 | 2.9.2 | 2.9.0 | 2.8.0 | fixed-this-run |
| 683 | high | dnspython | uv.lock | GHSA-vvf4-9x63-8xvv | `< 2.9.2` | 2.9.2 | 2.9.2 | 2.9.0 | 2.8.0 | fixed-this-run |
| 380 | high | ecdsa | uv.lock | GHSA-wj6h-64fc-37mp | `>= 0` | none | 0.19.2 | 0.19.2 | 0.19.2 | deferred-nofix |
| 664 | high | ecdsa | requirements-ci.lock.txt | GHSA-wj6h-64fc-37mp | `>= 0` | none | 0.19.2 | 0.19.2 | 0.19.2 | deferred-nofix |
| 612 | high | filelock | uv.lock | GHSA-v4x8-3wr5-3wq8 | `>= 3.20.4, <= 4.2.0` | 4.2.1 | 4.2.9 | - | 3.32.5 | fixed-this-run |
| 628 | high | msgpack | uv.lock | GHSA-j586-36cw-2gc2 | `< 1.2.3` | 1.2.3 | 1.2.4 | 1.2.3 | 1.2.2 | fixed-this-run |
| 385 | high | nltk | uv.lock | GHSA-8mgp-746c-j5xp | `<= 3.10.3` | 3.10.4 | 3.10.4 | 3.10.4 | 3.10.4 | already-fixed-graph-stale |
| 627 | high | nltk | uv.lock | GHSA-j456-xh4h-cpf2 | `<= 3.10.3` | 3.10.4 | 3.10.4 | 3.10.4 | 3.10.4 | already-fixed-graph-stale |
| 684 | high | nltk | uv.lock | GHSA-qg35-44qx-7vrr | `>= 3.10.0, <= 3.10.3` | 3.10.4 | 3.10.4 | 3.10.4 | 3.10.4 | already-fixed-graph-stale |
| 685 | high | nltk | uv.lock | GHSA-8fx7-8jr8-84rv | `<= 3.10.3` | 3.10.4 | 3.10.4 | 3.10.4 | 3.10.4 | already-fixed-graph-stale |
| 689 | high | nltk | uv.lock | GHSA-v8f3-6phw-6mh9 | `<= 3.10.3` | 3.10.4 | 3.10.4 | 3.10.4 | 3.10.4 | already-fixed-graph-stale |
| 690 | high | nltk | uv.lock | GHSA-r53h-rw34-8h97 | `<= 3.10.3` | 3.10.4 | 3.10.4 | 3.10.4 | 3.10.4 | already-fixed-graph-stale |
| 691 | high | nltk | uv.lock | GHSA-89p3-fcch-88ph | `<= 3.10.3` | 3.10.4 | 3.10.4 | 3.10.4 | 3.10.4 | already-fixed-graph-stale |
| 703 | high | nltk | uv.lock | GHSA-7mxv-7h3q-9324 | `<= 3.10.3` | 3.10.4 | 3.10.4 | 3.10.4 | 3.10.4 | already-fixed-graph-stale |
| 704 | high | nltk | uv.lock | GHSA-cc5r-64rf-75hg | `<= 3.10.3` | 3.10.4 | 3.10.4 | 3.10.4 | 3.10.4 | already-fixed-graph-stale |
| 709 | high | nltk | uv.lock | GHSA-32p6-cwhc-8r78 | `>= 3.10.0, <= 3.10.3` | 3.10.4 | 3.10.4 | 3.10.4 | 3.10.4 | already-fixed-graph-stale |
| 715 | high | nltk | uv.lock | GHSA-8846-p9w9-5frf | `<= 3.10.3` | 3.10.4 | 3.10.4 | 3.10.4 | 3.10.4 | already-fixed-graph-stale |
| 716 | high | nltk | uv.lock | GHSA-rh8m-wqhc-qmrf | `<= 3.10.3` | 3.10.4 | 3.10.4 | 3.10.4 | 3.10.4 | already-fixed-graph-stale |
| 719 | high | nltk | uv.lock | GHSA-j8g8-j4j7-8j54 | `>= 3.6, <= 3.10.3` | 3.10.4 | 3.10.4 | 3.10.4 | 3.10.4 | already-fixed-graph-stale |
| 723 | high | nltk | uv.lock | GHSA-wr3g-j6qj-xpgh | `>= 3.9.4, <= 3.10.3` | 3.10.4 | 3.10.4 | 3.10.4 | 3.10.4 | already-fixed-graph-stale |
| 659 | high | oauthlib | uv.lock | GHSA-7984-qgvg-3j9c | `< 4.0.0` | 4.0.0 | 4.0.1 | 4.0.0 | 4.0.0 | already-fixed-graph-stale |
| 660 | high | oauthlib | uv.lock | GHSA-3jp2-3mrg-2vxc | `>= 3.3.0, < 4.0.1` | 4.0.1 | 4.0.1 | 4.0.0 | 4.0.0 | fixed-this-run |
| 665 | high | oauthlib | requirements-ci.lock.txt | GHSA-3jp2-3mrg-2vxc | `>= 3.3.0, < 4.0.1` | 4.0.1 | 4.0.1 | 4.0.0 | 4.0.0 | fixed-this-run |
| 552 | high | pillow | uv.lock | GHSA-c6hw-5grf-ff96 | `>= 8.1.0, < 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 554 | high | pillow | uv.lock | GHSA-p4wg-p73j-c528 | `>= 5.1.0, < 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 555 | high | pillow | uv.lock | GHSA-pchr-8j38-3x4p | `<= 12.3.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 556 | high | pillow | uv.lock | GHSA-q45j-58j2-45rg | `>= 5.3.0, < 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 558 | high | pillow | uv.lock | GHSA-65qm-jvmh-6pqg | `>= 9.2.0, < 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 559 | high | pillow | uv.lock | GHSA-58r4-6rv3-gfh8 | `<= 12.3.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 562 | high | pillow | uv.lock | GHSA-7mwm-ghpf-9vrm | `<= 12.3.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 563 | high | pillow | uv.lock | GHSA-j4m9-6w36-pw47 | `>= 10.0.0, < 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 564 | high | pillow | uv.lock | GHSA-cp9v-662q-vvx9 | `>= 12.0.0, < 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 565 | high | pillow | uv.lock | GHSA-27h8-gf7j-v5hc | `<= 12.3.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 567 | high | pillow | uv.lock | GHSA-22hg-r758-rrw9 | `>= 7.2.0, < 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 572 | high | pillow | uv.lock | GHSA-jg86-v3jv-hrpm | `>= 5.1.0, < 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 573 | high | pillow | uv.lock | GHSA-gg2r-wvfm-q9rx | `>= 4.1.0, < 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 574 | high | pillow | uv.lock | GHSA-5xm2-6676-qcp9 | `>= 8.1.0, < 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 575 | high | pillow | uv.lock | GHSA-f2g6-542v-9j58 | `>= 5.1.0, < 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 581 | high | pillow | uv.lock | GHSA-g842-9rc4-69pw | `< 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 584 | high | pillow | uv.lock | GHSA-mrfp-p49p-3hf2 | `>= 5.1.0, < 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 586 | high | pillow | uv.lock | GHSA-3j72-p6qg-6xp7 | `< 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 587 | high | pillow | uv.lock | GHSA-g4qv-2jxx-769h | `>= 11.0.0, < 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 588 | high | pillow | uv.lock | GHSA-9v9v-9qvf-h2hj | `< 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 589 | high | pillow | uv.lock | GHSA-g7cr-3p24-7wf7 | `>= 9.4.0, < 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 592 | high | pillow | uv.lock | GHSA-78g4-xqwv-q3g8 | `>= 11.1.0, < 13.0.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 670 | high | pillow | uv.lock | GHSA-xvh5-g6gv-559v | `>= 5.4.0, <= 12.3.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 677 | high | pillow | uv.lock | GHSA-xcvg-w56q-r89m | `<= 12.3.0` | 13.0.0 | 13.0.0 | 13.0.0 | 13.0.0 | already-fixed-graph-stale |
| 491 | high | pyjwt | uv.lock | GHSA-r6x4-923q-g947 | `= 2.13.0` | 2.14.0 | 2.15.1 | 2.15.1 | 2.15.1 | already-fixed-graph-stale |
| 492 | high | pyjwt | uv.lock | GHSA-p4g4-x82p-q773 | `>= 2.4.0, < 2.14.0` | 2.14.0 | 2.15.1 | 2.15.1 | 2.15.1 | already-fixed-graph-stale |
| 493 | high | pyjwt | uv.lock | GHSA-9v7f-9g4p-ffgj | `<= 2.13.0` | 2.14.0 | 2.15.1 | 2.15.1 | 2.15.1 | already-fixed-graph-stale |
| 494 | high | pyjwt | uv.lock | GHSA-w2cx-738m-mc7w | `= 2.13.0` | 2.14.0 | 2.15.1 | 2.15.1 | 2.15.1 | already-fixed-graph-stale |
| 498 | high | pyjwt | uv.lock | GHSA-9j54-fg26-wv3r | `>= 2.13.0, < 2.14.0` | 2.14.0 | 2.15.1 | 2.15.1 | 2.15.1 | already-fixed-graph-stale |
| 579 | high | pyjwt | uv.lock | GHSA-pxh4-856f-4h89 | `<= 2.13.0` | 2.14.0 | 2.15.1 | 2.15.1 | 2.15.1 | already-fixed-graph-stale |
| 671 | high | soupsieve | requirements-ci.lock.txt | GHSA-mmhr-3c5m-f64f | `< 4.0.0` | 4.0.0 | 4.0.1 | 2.10 | 2.9.2 | fixed-this-run |
| 673 | high | soupsieve | uv.lock | GHSA-mmhr-3c5m-f64f | `< 4.0.0` | 4.0.0 | 4.0.1 | 2.10 | 2.9.2 | fixed-this-run |
| 675 | high | soupsieve | requirements-ci.lock.txt | GHSA-6655-6qjp-jx7x | `<= 2.10` | 3.0.2 | 4.0.1 | 2.10 | 2.9.2 | fixed-this-run |
| 680 | high | soupsieve | uv.lock | GHSA-6655-6qjp-jx7x | `<= 2.10` | 3.0.2 | 4.0.1 | 2.10 | 2.9.2 | fixed-this-run |
| 500 | high | urllib3 | uv.lock | GHSA-8988-9cw3-xx77 | `>= 1.26.0, < 2.8.0` | 2.8.0 | 2.8.0 | 2.8.0 | 2.8.0 | already-fixed-graph-stale |
| 501 | high | urllib3 | uv.lock | GHSA-vxq7-64xx-v4gw | `>= 1.10.3, < 2.8.0` | 2.8.0 | 2.8.0 | 2.8.0 | 2.8.0 | already-fixed-graph-stale |

## Owner decisions, 2026-11-30

* **chromadb:** stays embedded-only (`PersistentClient`). Re-check upstream for a fixed release monthly; nothing may start a Chroma HTTP server while these advisories are open.
* **ecdsa:** accepted. Guard: `tests/unit/test_hdwallet_uses_coincurve_not_ecdsa.py` fails if hdwallet's secp256k1 backend stops being `coincurve` (proven by forcing `USE = "ecdsa"` before collection: the constant test fails).
* **Docker image:** to be built from `requirements.lock`, as its own reviewed change. `--legacy-peer-deps` on `npm ci` is unchanged.
