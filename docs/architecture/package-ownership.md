# Package ownership and import boundaries

This is the policy that `package_register.toml` measures and
`scripts/ci/gate_package_ownership.py` enforces. The register has cited this path
since it was written; the document did not exist until 2026-10-08, which meant the
register's two failing edges could not be argued against a written rule — the
register was the only surviving statement of it.

## The rule

Only **top-level Python packages** are in scope: a directory is a package here if
it contains `__init__.py`.

1. Every such package is registered in `package_register.toml` with five fields:
   `domain`, `status`, `tier`, `imports`, `forbidden_importers`.
2. An import from one registered package to another must appear in the
   **importer's** `imports` list.
3. A target's `forbidden_importers` overrides the importer's `imports`: an edge
   that is listed and also forbidden is still a violation.
4. Adding a package or an edge is a reviewed change to the register, not a side
   effect of a feature commit. The gate rejects an unlisted edge; the test suite
   rejects it with the source location, and also rejects a register that lists an
   unknown or misspelled target, so the allow-list cannot rot into a rubber stamp.

The register records **today's edges**, not an idealised graph. Its purpose is to
make a new dependency a decision somebody makes on purpose.

## How it runs

| Where | What |
|---|---|
| Pre-commit hook | `scripts/ci/gate_package_ownership.py` — recorded in `docs/GATE_EVIDENCE.toml` as the `package-ownership` gate, with `tests/unit/test_package_ownership_gate.py` as its evidence |
| CI | the `gate-package-ownership` job in `.github/workflows/tests.yml` |

Both run the same checker with no environment, so local and CI verdicts agree.

## The `redis` special case

`redis/` is not a Python package at all: it is the Redis server configuration
directory (configs, sentinel, entrypoint). It carries an `__init__.py` because
without one the directory still shadows the installed `redis` library whenever
the project root is on `sys.path` — the shim loads the site-packages package under
the canonical name and re-exports it.

It is registered as a package with an empty `imports` list so that **imports of
the Redis driver are visible to the gate**. That is what makes an
`execution -> redis` edge a measurable thing rather than an invisible one.

## Decisions

**2026-10-08 — `execution` may reach `WatchError` through `cache`, not through the
driver.** `execution/redis_state.py` catches `WatchError` around `pipe.execute()`
to turn a lost account lease into a `TimeoutError`. The client is *injected*
(`redis_client` is a constructor argument), so `execution` has no Redis
dependency of its own — it needed the exception type raised by a client it was
handed. `cache` is already permitted to `execution` and `cache/redis_client.py`
enforces TLS in production (`_enforce_tls` refuses a plaintext `redis://` URL,
because credentials travel in clear over one), so the exception is re-exported
there by a module-level `__getattr__` (PEP 562). That keeps the reviewed layering
and adds no import-time dependency on the driver. The alternative — adding
`redis` to `[package.execution].imports` — was rejected as a smaller diff with a
worse meaning: it would license the driver edge everywhere in the package rather
than name the one type that was actually needed.

**2026-10-08 — `ml` may import `cache`.** `ml/drift_detector.py` calls
`cache.redis_client.get_redis` for the deployment-shared drift report, falling
back to process-local state (and saying so) when it is unavailable. The register
permitted `ml -> redis` and forbade `ml -> cache`, while this package reaches the
driver directly in `ml/live_inference.py` and `ml/sharpe_circuit_breaker.py`. The
rule therefore **forbade the one entry point that enforces TLS and permitted the
two that do not**. `cache` is now allowed. The alternative — rewriting the drift
detector to use the raw driver and enforce TLS itself — would have duplicated a
security control in a second place, which is the defect this gate exists to make
visible.

Both decisions are recorded beside the affected entries in the register, so a
reader of the allow-list sees the reason where the permission is granted.

**2026-10-18 — `data_layer` may read `data_feed`, and only read it.** `data_layer/quotes.py`
reads the state of an already-running ingestion singleton (`data_feed.multi_source_feed._feed_instance`)
and never starts one, so a quote read has no side effect. The edge is recorded in the
register with its review date rather than removed, because the seam that would remove
it (a provider interface) would add machinery with no behaviour change. Any new
`data_feed` import from `data_layer` should be read against this entry, not
extended silently.

**2026-10-18 — approval storage sits behind a contract owned by `core`.** Before this
decision `core/ai_tool_permissions.py` imported `persistence`, so the core package
depended on its own storage implementation. The contract now lives where it is
consumed:

- `core/ai_tool_permissions.py` defines the `ApprovalStore` protocol and
  `ApprovalStorageError`. Core imports nothing from `persistence`.
- `persistence/approval_store.py` (`DurableApprovalStore`) implements the protocol
  and subclasses core's error, so `persistence -> core` is the only edge.
- The composition roots inject the store: `ai/departments.permission_registry()`
  (through `default_approval_store()`) and `api/superadmin/ai_operations.py`.
- A `ToolPermissionRegistry` built **without** a store refuses every approval with
  `ApprovalStorageError`. It does not fall back to process memory. A silent in-memory
  default would let an approval granted in one worker be missing in another, and
  would appear to work in tests while doing so.

`migrations` is registered as a `persistence`-domain supporting package with no
imports (it is SQL), and `ai`, `api` and `tests` gain the `persistence` edge because
they compose or exercise it. The gate's `tests/unit/test_package_ownership_gate.py`
pins the reverse: a `core -> persistence` import is a violation.

## What this gate does not cover

- **Third-party edges.** Only registered repository packages are checked; that
  `ml` imports `numpy`, or `api` imports `fastapi`, is out of scope here.
- **Dynamic imports.** `importlib.import_module("cache.redis_client")` inside a
  function is invisible to an AST scan of `import` statements. This is a real
  gap, and the reason the rule is "declare the edge" rather than "the checker
  will catch you".
- **Relative imports.** `from . import x` cannot cross a top-level package, so it
  needs no entry.
- **Commented and documented imports.** The scan reads the AST, not the text: a
  docstring or comment naming a package is not an import. `tests/unit/test_package_ownership_gate.py`
  pins that, because a comment describing the boundary must not itself breach it.
- **Whether the edge is a good idea.** The gate enforces that an edge was
  *decided*. The decision is this document's job.


## 2026-12-17 — `ml` may import `ai`, for signed artifact manifest verification

`ml/__init__.py` (`_verify_optional_supply_chain_manifest`, line 308) lazily imports
`Manifest` and `verify_manifest` from `ai.supply_chain.manifest` so model loading can
verify HMAC-signed manifests when `MODEL_MANIFEST_VERIFY` is enabled or a manifest
and key are present. `ai/supply_chain/manifest.py` imports only the Python standard
library, and the import runs lazily inside the helper (so `gate_j_circular_imports.py`
remains clean). Duplicating the verification helper inside `ml` would fork the signed
manifest format. This register entry covers that single verification helper, not
arbitrary imports from `ai`.

## 2026-11-05 — `ai` may import `strategies`, for one call

The research department reports the market regime for the approved universe, and the
council reads that report as a positioned finding. The detector is
`strategies.regime_router.detect_regime`, so `ai/departments/research.py:58` imports it
— an edge the register did not permit, found by the package gate on the first full
sweep after the multi-symbol regime work landed.

Three ways out, and two were worse. Copying the detector into `ai` forks the
definition of a regime: the council would then disagree with the router about what
"trending" means, which is the class of defect the regime reading was built to remove.
Pointing at `ml.regime` instead is not the same function — that one is an HMM whose
fitted artifacts none of these exports have, so the call would fail at the data rather
than at the boundary. So the edge is registered, and named for what it is: `ai` reads
the regime detector, not "the strategies package".

`strategies` imports `core`, `ml` and `security`, and `ai` already imports `core` and
`ml`, so the register stays acyclic. The alternative the platform has used before —
re-exporting through an already-permitted package via PEP 562 (`cache` re-exporting
`WatchError` to `execution`) — does not apply here: `ml` may not import `strategies`
either, so any re-export would have been the same new edge wearing a hop.

## 2026-10-17 — register existing migration and approval-store boundaries

The package register now records the existing `migrations` and `persistence` directories because both contain `__init__.py` and are therefore in scope for the package gate. `migrations` contains schema scripts and has no repository-package imports. `persistence` contains the SQLite-backed `DurableApprovalStore` and has no repository-package imports; `core` uses it for durable, fail-closed approval records, and the relevant tests exercise that same boundary. The explicit `core -> persistence` and `tests -> persistence` edges describe those observed imports; they do not authorize arbitrary dependencies.

`data_layer -> data_feed` is recorded for the existing quote read path in `data_layer/quotes.py`. That path only reads an already-running in-process feed instance and deliberately does not initialize or start ingestion as a side effect of a quote read. This register entry records that current code path; it is not permission to route execution-kit or live-trading authority through the quote service.


The same register update records `core -> monitoring`: the pre-existing live-trading gate emits paper-clock and Sharpe-gate alerts when those qualification checks block. The alert calls are best-effort and exceptions are caught; the gate returns the blocked result independently, so monitoring availability cannot grant trading permission.
