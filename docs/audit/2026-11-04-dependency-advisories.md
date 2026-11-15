# Dependency advisories, measured — 2026-11-04

**Why this document exists.** Every push to this repository is answered with
`remote: GitHub found 169 vulnerabilities on HACKLOVE340/HOPEFX-AI-TRADING's
default branch (11 critical, 71 high, 69 moderate, 18 low)`. That number is
GitHub's, about a branch this work is not on, over manifests this repository does
not all install. Repeating it in a status report would be quoting an alarm
nobody has read. This file is the reading.

Two measurements, both re-runnable, plus the one finding neither of them can
close.

## What was measured

| Ecosystem | Command | Result |
|---|---|---|
| Python (the CI lock) | `.venv/bin/pip-audit -r requirements-ci.lock.txt --format json` | **2 advisories in 1 package**: `ecdsa==0.19.2`, `PYSEC-2026-1325`, **no fixed version published** |
| npm (the installed frontend tree) | `cd frontend && npx --no-install npm audit --json` | **20 advisories: 18 moderate, 2 low, 0 critical** — all in dev tooling (`eslint`/`minimatch` chains), none in the shipped bundle |

The npm count is the installed tree, not `package-lock.json` in the abstract, and
`npm audit` classifies them by the fix it would apply: the two `low` and
eighteen `moderate` items are transitive lint dependencies whose only offered fix
is `eslint@4`, a major downgrade. They are build-time, not runtime, and the
bundle does not include them.

## The one finding that is not closed

`ecdsa 0.19.2` reaches the CI lock through `hdwallet>=3.6.1,<4.0.0`, which
`payments/crypto/address_generator.py` uses for HD address derivation. The
advisory has **no fix version** — `pip-audit` reports `fix_versions: []` — so
"upgrade it" is not available, and a Dependabot alert for it cannot be cleared by
reading it.

What is actually at risk, stated as far as this repository can establish it: the
`ecdsa` package is pure-Python and has a documented timing side channel in scalar
multiplication. In this platform it is used to derive addresses, not to sign
transactions with a hot key; the derivation runs server-side against the wallet
seed. A co-located attacker able to time those derivations repeatedly could learn
about the seed, which is the same threat model that makes pure-Python ECC
unpopular rather than a claim that this deployment has such an attacker.

The decision is the owner's, and there are three honest options:

1. **Accept it**, with this document as the rationale, and the exposure narrowed
   to "address derivation on a host we control".
2. **Replace `hdwallet`** with a maintained derivation library that binds to a
   compiled implementation (`bip_utils` over `coincurve` is the usual pick). This
   is a payments-path change and needs its own tests: addresses must be identical
   for the same seed, or customers' deposits go to an address nobody watches.
3. **Move derivation off the request path** to a dedicated, isolated process, so
   the timing channel is not observable from anything that serves traffic.

Until one of those is done, this is recorded rather than fixed, and it is the
only adjudicated-by-me Python advisory in the CI lock.

## What this document is not

It is not a claim that the other 168 GitHub alerts are false positives. The
GitHub alert set covers every manifest on the default branch, including
ecosystems and lockfiles this branch does not build, and the Dependabot API
refused this session's credentials (`Resource not accessible by integration`), so
the alerts could not be listed one by one from here. What could be measured was
measured; what could not be measured is not called clean.
