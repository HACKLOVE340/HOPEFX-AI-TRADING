# Authorised security scans

Status: **built.** The runner is defensive, staging-only, and refuses to scan
anything that is not explicitly registered. It is mounted at
`/api/superadmin/scans` behind `require_superadmin_2fa`.

This document is the operator guide. The reasoning behind each control lives in
the module docstrings and in `docs/GATE_EVIDENCE.toml`.

## What it is for

Point read-only scanners at hosts this platform already owns, and track what
they find. Nothing here exploits, brute-forces, or persists anything: there are
no exploit, command-and-control, evasion or persistence modules, and no code
path can be made to run one.

## The four controls, in the order they are checked

1. **Scope** (`security/authorized_scan/scope.py`). The target must be
   registered, must be staging, and must appear in the deployment allowlist when
   one is set. Scope is re-checked at run time, *after* approval, so removing a
   registration stops a run that was already approved.
2. **Two-person approval** (`approvals.py`). A different 2FA-verified
   superadmin must approve. Approvals expire (one hour by default) and are
   single-use.
3. **Kill switch** (`store.py`). Persisted on disk, so a restart or scale-out
   cannot silently re-enable scanning. Re-read before *every* network request,
   so it stops a run in progress, not just runs that have not started.
4. **Audit chain** (`store.py`). Append-only, hash-chained, fsync'd per entry.
   Editing or removing any entry invalidates every entry after it.

The runner (`runner.py`) checks all four, then **consumes the approval before
opening a socket**. That ordering is deliberate: a run that crashes halfway
leaves a spent approval, never a reusable one.

## Checks

Built in and on by default — all read-only:

| Check | What it does |
|---|---|
| `tls_configuration` | TLS handshake on :443; reports obsolete protocol versions, weak ciphers, unverifiable chains, and certificates inside 30 days of expiry |
| `security_headers` | GETs `/`; reports missing HSTS, CSP, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` |
| `exposed_admin_paths` | GETs a fixed list of fourteen paths; a 200 to an unauthenticated GET is the finding. 401/403 means something is protecting it, which is the desired state |
| `outdated_software_versions` | Reads `Server` / `X-Powered-By` banners. No CVE database is consulted — a host that exposes no banner is reported `unmeasured`, not "current" |
| `open_ports` | TCP connect to a fixed list of thirteen ports; a sensitive port (21, 23, 25, 3306, 5432, 6379, 9200, 27017) accepting a connection is high severity |

External scanners (nmap, ZAP baseline, testssl) are **off by default** and stay
off until the deployment sets `SECURITY_SCAN_EXTERNAL_TOOLS`. They run with
fixed argv; callers never supply flags. `assert_defensive` refuses any profile
carrying an offensive token, and every committed profile is asserted clean by
the test suite.

## Budget and rate limiting

One `Probe` mediates every network call, with a default budget of 40 requests,
120 seconds and 256 KB per response, and a 0.25 s minimum interval between
requests. A run that exhausts its budget **stops** and reports the checks that
never ran as `Not run`. Redirects are reported and not followed — following one
would take the probe to a host that was never in scope.

## Defensive anomaly detection

The inward-looking half: not "is the host configured safely?" but "is the
platform *behaving* unusually?". Read-only; it reports and a human decides.
`GET /api/superadmin/scans/anomalies?symbols=XAUUSD`.

| Section | What it flags |
|---|---|
| `ticks` | Returns improbable against the series' own volatility (default 6 robust sigma) |
| `orders` | Accounts whose order count in the window reaches the burst threshold (default 50) |
| `accounts` | Source addresses generating authentication failures past the threshold (default 20) |

Two details worth knowing:

- **The tick baseline is robust.** A plain mean and standard deviation let a
  spike inflate the very deviation it is measured against: with 39 quiet
  returns and one 40% jump the z-score comes out at 4.98, *under* a threshold
  of 6, so the most obvious anomaly in the series is missed. The scale is a
  median absolute deviation, which a single point cannot move.
- **A spike is two anomalies, not one.** It is an edge in a return series:
  one going up into it, one coming back down.

Sections are independent. A dead tick store reports `unmeasured` and does not
hide an order burst found in the same request.

## Unmeasured is absent, not zero

A check that cannot complete reports `status="unmeasured"` with a reason. It
never contributes an empty findings list, because an empty list reads as "we
looked and found nothing" and a check that never finished has not looked.

## Operating it

```bash
# 1. Register a staging host (2FA superadmin)
curl -X POST /api/superadmin/scans/targets \
     -d '{"host":"staging.example.com","environment":"staging"}'

# 2. Request a scan — authorises nothing on its own
curl -X POST /api/superadmin/scans/approvals \
     -d '{"host":"staging.example.com","checks":["tls_configuration","security_headers"]}'

# 3. A *different* 2FA superadmin approves
curl -X POST /api/superadmin/scans/approvals/<id>/approve -d '{}'

# 4. Run it
curl -X POST /api/superadmin/scans/runs -d '{"approval_id":"<id>"}'
```

Stop everything immediately:

```bash
curl -X POST /api/superadmin/scans/kill-switch -d '{"enabled":true,"reason":"incident"}'
```

Clearing it is gated as tightly as setting it, so an attacker with a session
cannot re-enable scanning after an operator stopped it.

Verify the audit log has not been edited:

```bash
curl /api/superadmin/scans/audit/verify
```

## Environment

| Variable | Default | Notes |
|---|---|---|
| `SECURITY_SCAN_STAGING_HOSTS` | *(empty)* | Comma-separated deployment allowlist. When set, a host must appear here **as well as** in the store — an attacker with a superadmin session can edit the store, not the deployment environment |
| `SECURITY_SCAN_ALLOW_PRODUCTION` | *(unset)* | Production scanning is refused unless this is set |
| `SECURITY_SCAN_EXTERNAL_TOOLS` | *(unset)* | Enables the nmap / ZAP / testssl adapters |
| `SECURITY_SCAN_STATE_DIR` | `state/security_scan` | Where targets, findings, approvals, runs, the kill switch and the audit log live. Gitignored — runtime data, not source |

## State

All state is JSON under `state/security_scan` (gitignored), written atomically
via a temporary file and `os.replace`, so a crash cannot leave a half-written
findings file that parses as "no findings". The audit log is a separate
append-only JSONL file, fsync'd per entry.

## Evidence

Ten rows in `docs/GATE_EVIDENCE.toml` (`authorized_scan_*`) name the injected
defect for each control. Tests: `tests/unit/test_authorized_scan.py` (38) and
`tests/unit/test_authorized_scan_anomalies.py` (16) — 54 in total. Each control
is tested both for the refusal and, by injecting the defect away, for proof
that the refusal came from that control.
