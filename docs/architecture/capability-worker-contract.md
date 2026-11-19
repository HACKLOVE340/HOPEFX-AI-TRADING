# Capability Worker Contract (CA-13, CA-16, CA-17)

## Scope

This document defines the safe worker contract for active capability
execution, the supply-chain evidence required for each adapter, and the
persistent host requirements. It is a **design document** — the worker
runtime is not deployed here. No active HackingTool entry is installed or
executed by this repository.

## CA-13 — Active HackingTool Execution Worker Contract

### Design, not deployment

Active HackingTool entries (scanners, recon tools, exploit frameworks)
require isolated per-tool workers with strict resource and network controls.
This contract is designed but **not run** in the current release.

### Worker requirements

Each active-tool worker must satisfy all of the following before it is
considered deployable:

1. **Isolated per-tool workers**
   - One worker process per tool, never a shared pool that could mix
     tool state or credential scope.
   - Each worker is pinned to a specific tool version (commit hash or
     release tag), never `latest`.

2. **Verified installation provenance**
   - The tool binary or package is fetched from a reviewed upstream
     source.
   - A hash (SHA-256) or signature is verified before the worker starts.
     If the upstream provides a signature, it is verified; if not, the
     hash is recorded and checked on every start.
   - An SBOM (Software Bill of Materials) is generated at install time
     and stored alongside the tool.

3. **Non-root execution**
   - Workers run as an unprivileged OS user with no sudo, no root, and
     no access to host credentials or secrets.

4. **Resource and time limits**
   - Wall-clock timeout (e.g. 180s default, configurable per tool).
   - CPU time limit (e.g. 120s).
   - Memory limit (e.g. 2 GiB address space).
   - File-descriptor and process-count limits.

5. **Default-deny egress**
   - Workers have no outbound network access by default.
   - Egress is allowlisted per tool — only the specific endpoints the
     tool is reviewed to contact.
   - No raw socket access, no DNS rebinding, no SSRF to internal
     services.

6. **No host filesystem access**
   - Workers operate on a temporary, scoped working directory.
   - No access to host paths, databases, or other services' data.

7. **Explicit uninstall ownership**
   - Each worker registers its install location at startup.
   - Uninstall removes exactly that location and its SBOM.
   - No worker can modify another worker's files.

### Execution classes

The broker's three execution classes (CA-14) map to worker deployment:

| Class | Worker deployment |
|-------|------------------|
| `read_only` | No worker needed; runs in-process or as a metadata query |
| `active_check` | Worker with interactive confirmation and scoped allowlist |
| `high_impact` | **Not deployed.** Documentation-only, unavailable through the broker |

### What this document does NOT do

- Does not install, run, or download any active HackingTool entry.
- Does not create a persistent worker process.
- Does not modify any existing application behavior.

---

## CA-16 — Reproducibility, Redistribution, and Supply-Chain Evidence

### Per-adapter evidence requirements

Every capability adapter that is installed (not merely catalogued) must
carry the following evidence:

1. **Pinned release or commit**
   - Each adapter records the exact upstream version (commit hash or
     release tag) it was built against.
   - `latest` or floating version ranges are not acceptable.

2. **Hash or signature verification**
   - When the upstream supplies a signature, the adapter verifies it
     before use.
   - When no signature is available, a SHA-256 hash is recorded and
     checked on every invocation.

3. **Upstream notices preserved**
   - The upstream license, terms of service, and attribution notices
     are preserved and surfaced in the adapter's `describe()` metadata.

4. **Modification inventory**
   - Any modifications made to the upstream tool are documented in a
     diff inventory, so the difference between upstream and deployed is
     auditable.

5. **SBOM generation**
   - A Software Bill of Materials is generated at install time and
     stored with the adapter's metadata.

6. **Security-update review schedule**
   - Each installed adapter is reviewed on a defined schedule (e.g.
     monthly) for upstream security advisories.
   - The review result is recorded in the adapter's status.

### Catalogue vs. installed

A catalogue entry is **metadata only**. It does not imply installation,
health, or authorization. Supply-chain evidence is attached when the
adapter is **installed**, not when it is merely catalogued.

### License non-inference

A catalog repository's license does not imply approval for redistribution.
Each adapter's license review is a separate, explicit check recorded in
the adapter's metadata (`license_review` field in `CapabilityMetadata`).

---

## CA-17 — Persistent Isolated Worker Host

### Current state

The current sandbox is a short-lived, in-process Python sandbox. It
supports read-only and reference adapters but **cannot** host persistent
active-tool workers with raw-network controls.

### Required persistent host

Before any active-tool worker is deployed, a persistent host must be
provisioned with:

1. **Host selection**
   - A local or properly provisioned cloud instance, separate from the
     main application process.
   - The host is dedicated to capability workers — it does not run the
     trading application.

2. **Network isolation**
   - Worker ports are bound to private interfaces only (e.g.
     `127.0.0.1` or a private VPC subnet).
   - No public ingress to worker ports.
   - Egress is default-deny with per-tool allowlists (see CA-13).

3. **Non-root execution**
   - Workers run as an unprivileged user.
   - No root, no sudo, no host credential access.

4. **Resource controls**
   - cgroups or equivalent for CPU, memory, and process limits.
   - Per-worker resource quotas enforced at the OS level.

5. **Storage limits**
   - Workers write to a scoped, temporary directory with a size cap.
   - No persistent storage of tool output beyond the retention policy
     defined in the adapter's configuration.

6. **Verification before deployment**
   - Before any worker is started, the host's network and resource
     controls are verified with a test that proves the isolation
     boundaries hold.

### What this document does NOT do

- Does not provision, configure, or start any persistent host.
- Does not deploy any worker.
- Does not change the current application's runtime behavior.
