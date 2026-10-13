# Device and geospatial framework — first vertical slice

**Date:** 2026-10-13 · **Commit under work:** `97811d4` (owner spec, 20 DEV + 8 GEO contracts)
**Status:** framework implemented and executed (177 tests, 8 files); **no adapter, no API surface, no UI yet** — see *What is not done*.
**Extended 2026-10-13** by the owner's `cc1befe` (40 further contracts, EXT-121–160, with an explicit DEV/GEO crosswalk).

---

## 1. The question this answers

The owner asked, in the middle of this work:

> Do you have many things that are read only but we need them to be operational so the AI hub can operate in real time … like a professional AI operator?

That question is the reason this slice exists, so it is answered with measurements rather than an
impression. Every number below has its denominator, and each was produced by a script in this
repository or a one-line invocation named next to it.

### 1.1 Where the platform actually stands

| Measure | Result | How it was measured |
|---|---|---|
| API routes | **1101** — 625 GET (56 %), 476 write (43 %) | AST walk of `api/**/*.py`, counting FastAPI route decorators |
| API modules with **no write route at all** | **17 of 106** | same walk, grouped by file |
| Screens that can act | **107 of 125** | write-capable helpers parsed out of `frontend/src/hooks/useApi.ts`, then matched against each page |
| Screens that only display | **3 of 125** (`PatternDetector`, `PositionDetail`, `BillingSection`) | as above |
| Write routes with **no frontend reference** | **56 of 476** | route tails matched against all non-test frontend source |

**A correction worth recording.** The first pass reported *35* display-only screens. It was wrong:
the test matched raw `api.post(...)` calls and missed every screen that writes through a typed
helper such as `superadminApi.setFeatureFlag(...)`. `FeatureFlagsSection.tsx` was named in that
list and it *does* toggle flags. The instrument was fixed and re-run before the number was used —
the corrected figure is 3, and the corrected list is above.

### 1.2 The gaps that are real

Of the 56 unreferenced write routes, most are correctly server-to-server (a Stripe webhook has no
business being called by a browser). The genuinely operator-facing ones:

| Route | Why it matters |
|---|---|
| `DELETE` / `PATCH` `/api/trading/positions/{id}` | amend or close a position — no frontend reach |
| `POST` `/api/admin/risk-settings` | set risk limits — no frontend reach |
| `DELETE` `/api/billing/payment-methods/{id}` | remove a card — a user can add one but not remove one |
| `DELETE` / `PATCH` `/api/accounts/teams/{team_id}/members/{member_id}` | team membership — no frontend reach |
| `api/superadmin/trading_oversight.py` | **5 GET, 0 write**: a superadmin can see every account's exposure and the whole book, and cannot intervene *from that module* |

### 1.3 The AI Hub specifically

| Surface | Read | Write |
|---|---|---|
| `api/ai_core.py` | 18 GET | 0 |
| `api/ai_core_actions.py` (mounted via `core/router_registry.py`) | 2 GET | **4** — explanation, review-task create, review-task decision, tool call |
| ToolBus | described in `ARCHITECTURE.md` as **fixed read-only calls** | 0 |

So the hub can **observe, explain, propose and ask a human to decide**. It cannot *operate*: there
is no authorized action layer that turns a decision into a bounded, deadline-carrying,
verification-requiring act on the world. That is the real answer to the question — the deficit is
not "too many GET routes", it is "no action path with an observation to close it".

### 1.4 What "operational" has to mean here

Being read-only is **correct** for audit, evidence, transparency, compliance records and logs;
making those writable would be a defect. The distinction that matters is not read vs write, it is:

> does the operator have an **authorized action path** that carries a deadline, requires an
> observation before claiming success, records who asked for it, and names its refusals?

This framework is that path, built once, for devices and vehicles first — the same shape the
platform already uses for acknowledging an incident (`WP-12`). Adopting it for trading and
administrative actions is the next slice, and the ledger above is the work list.

---

## 2. What was built

`devices/` — 13 modules, no sockets, no sleeps, no clock reads except one passed in.

| Module | Contract it enforces |
|---|---|
| `manifest.py` | Typed adapter manifests: authority ladder (read < control < sensitive < motion), per-parameter bounds, certification (spec < simulator < hardware), and `capability_state()` — the five-state answer that replaces a boolean |
| `authority.py` | Enrollment with fingerprints; grants scoped to devices, levels and time; seven distinct scope verdicts (revoked outranks expired; cross-owner is not "not found") |
| `registry.py` | Catalog, discovery **inside the caller's scope**, duplicate-name and spoofed-fingerprint conflicts, headline counts that cannot be mistaken for delivered hardware |
| `gateway.py` | Local bridge identity, health, rotation — a rotated gateway voids in-flight physical work rather than inheriting it |
| `telemetry.py` | Readings with unit, source, observed-at and received-at; `unmeasured` is `None` and never zero; stale, reordered, duplicated and implausible-clock cases each labelled |
| `dispatch.py` | The eight states; nonce single-use; deadline; **completion requires an observation**; contradiction is evidence the deadline rules on; stop modelled separately because remote stop delivery can fail |
| `automation.py` | Durable schedules with bounded retries; no replay of motion or access after a restart; a person's override outranks the schedule |
| `credentials.py` | Secrets by reference, resolved after a scope check, redacted by key name and by value shape; a leak detector so "we redact" is checkable |
| `motion.py` | The aspirational workflows with their blocking dependencies named; `send_destination` is a control command and says in its own description that it does not drive |
| `simulator.py` | An in-process device with four behaviours — acts, acknowledges without acting, swallows, fails — and a command log that records what became of each attempt |
| `catalog_defaults.py` | Seven classes: 5 `spec_only` (Matter light/plug/lock, ONVIF read-only camera, Tesla Fleet subset) and 2 `simulator_verified`. **Zero hardware-verified**, and a test asserts it stays that way until a device exists |
| `geospatial.py` | Places, access classes with viewing/recording rights separate, published-view directories, routes, nearby vehicles from authorized sources only, observed-vs-inferred environment data, imagery metadata, geofences with retention |
| `__init__.py` | `describe_platform()` — assembled from the registry so it cannot drift from what will dispatch |

### 2.1 Executed evidence

**126 tests across 7 files**, all passing (`python -m pytest tests/unit/test_device_*.py tests/unit/test_geospatial_contracts.py`):

| File | Tests | What it proves |
|---|---|---|
| `test_device_capability_states.py` | 17 | Documented ≠ implemented; simulator ≠ hardware; firmware invalidation; a read-only device refuses writes by name; identity conflicts |
| `test_device_authority_is_not_implied.py` | 15 | Read does not imply control, control does not imply access; expiry and revocation are distinct; cross-owner ≠ unknown |
| `test_device_dispatch_is_an_observation.py` | 21 | ACK never completes; the deadline rules on contradictions; nonce single-use; parameter refusals; the operator's unknown-outcome queue |
| `test_device_telemetry_and_credentials.py` | 20 | Unmeasured ≠ zero; measured zero survives; stale/reordered/duplicate/implausible-clock; redaction by name and by shape; scope and revocation |
| `test_device_motion_and_automation.py` | 16 | Motion refused with all six missing items named; stop semantics; no schedule replay after restart; human override wins |
| `test_device_pipeline_end_to_end.py` | 12 | The four behaviours through the whole pipeline; only "acts and reports" completes; loss of link produces `unknown`, not a retry, not a guess |
| `test_geospatial_contracts.py` | 25 | Nothing configured shows nothing; fixtures are labelled; live imagery refused; no private-car code path; fences revoke and expire |

Seven gate rows added to `docs/GATE_EVIDENCE.toml`; `gate_evidence.py --check` reports
**42 gates, 42 proven able to fail, 0 unproven**.

### 2.2 Design decisions taken during the build

Four were changes to the framework, forced by a test that failed for the right reason:

1. **A contradicting observation is not a verdict.** The first implementation failed a command the
   moment a reading disagreed with it. A device that has not applied a command yet and a device
   that never will are indistinguishable at that moment, and an early "failed" invites an operator
   to re-send a command that is about to succeed — a double actuation. Now: contradiction is
   recorded as evidence, the deadline rules on it, and the three outcomes are distinct —
   *observed and satisfied* → `completed`, *observed and contradicted* → `failed` with the evidence
   quoted, *never observed* → `unknown`.
2. **A fixture provider must be usable and labelled.** Refusing everything that is not "live" made
   the reference path dead code. Now only `not_configured` refuses; a fixture answers with its state
   attached to every response, and a test asserts fixtures are never counted as live providers.
3. **Motion parameters are required, not defaulted.** Asking for a physical movement without
   stating speed is refused, because intent should be explicit when the output is mechanical.
4. **The simulator's command log records outcomes.** A delivered-and-dropped command and an
   attempt that never left the process must not look the same in the record.

---

## 3. What is not done

Stated plainly, because the framework being complete is not the work being complete:

1. **No adapter speaks to any real device.** All five documented classes are `spec_only`. Nothing
   in this repository has controlled a light, a lock, a camera or a car, and the catalog says so
   per operation rather than in a footnote.
2. **No API surface and no UI.** `devices/` is a library with tests. It is not mounted, and no
   screen renders it. That is the next slice: an `api/superadmin/devices.py` sub-router and a
   device workspace that displays capability state, telemetry freshness and the action lifecycle.
3. **No persistence.** Registry, grants, actions and automations live in memory; a restart loses
   them, which is *why* `automation.py` refuses to replay rather than pretending to resume.
4. **The geospatial provider contracts have no live implementation.** The fixture in the test file
   exists to exercise the paths, and is labelled a fixture everywhere it appears.
5. **The trading and administrative action gaps in §1.2 are untouched.** They are recorded, not
   fixed.
6. **The vehicle aspiration is unchanged and must stay unchanged** until an authorized autonomous
   service is proven per region. It is recorded as a blocked workflow with its dependencies named,
   which is the honest end state for it.

## 4. Claim boundary

The framework's guarantees are asserted by executed tests against in-process code. No claim is made
about any physical device, any vendor's live service, any satellite provider, or the platform's
ability to drive anything. The speculative parts of the owner's request — unattended vehicle
retrieval, unattended robot work, live satellite awareness — are recorded as **unsupported** with
their missing dependencies, and the refusal is the deliverable for each of them.


---

## 5. The EXT-121–160 cluster (owner commit `cc1befe`)

The owner's follow-up adds 40 detailed contracts and an explicit crosswalk telling implementers to
*implement shared behavior once while retaining every acceptance criterion*. That crosswalk maps
DEV-001–020 and GEO-001–008 onto the new rows, so the framework already built covers the device
half. What was genuinely new is the **map and location** cluster, now implemented at the framework
level in two further modules.

### 5.1 New coverage

| Contracts | Module | What it holds |
|---|---|---|
| EXT-122, 123, 125, 126, 127, 130, 140, 141, 143, 144 | `devices/location.py` | Permission states with four distinct refusals; coordinates validated and never repaired (`0,0` refused *because* it is what a defaulted fix looks like); bounded, self-stopping follow sessions that end when permission is withdrawn; trajectories that carry their gaps rather than drawing across them; disambiguation as a question; shares scoped to a recipient, with revocation ≠ expiry and reduced precision applied to the fix itself; durable watches that do not back-fill slept-through windows; indoor positioning answered as unsupported with what it would require |
| EXT-131, 132, 133, 134, 135, 138, 142 | `devices/maplayers.py` | No layer renders without attribution *and* terms *and* a configured provider; live-layer budget checked before the subscription opens, with unmeasured cost staying unmeasured; catalogue queries against a stated area and window with acquisition time, cloud, resolution and rights on every scene, never labelled live; band inspection that computes no index; scene comparison that reports metadata differences and explicitly declines to interpret pixels; terrain/3D answered as unconfigured rather than faked |
| EXT-145, 146, 154–160 | existing modules | Already covered by the adapter registry, scoped enrollment, typed dispatch, receipts, stop, expiry/replay and simulation contracts — plus **EXT-160 connector lifecycle** added to `registry.py`: retirement refuses with the replacement named rather than deleting the adapter silently |

### 5.2 Executed evidence

`tests/unit/test_location_and_map_contracts.py` — **47 tests**, plus 4 lifecycle tests added to the
capability suite. The framework total is now **177 tests across 8 files**, all passing, and
`gate_evidence.py --check` reports 42/42/0 with two further rows recording how these gates fail.

### 5.3 Defects found by writing these tests

Three, all fixed in the same commit:

1. **The catalogue computed ages against the wall clock.** Two identical queries could return
   different ages for the same scene. `query_catalogue` now takes the caller's clock and threads it
   into every product, so a reviewer re-running the call gets the same number.
2. **A fixture provider was refused along with "not configured".** That made the reference path
   dead code — untestable and useless to an operator with a supplied data set. Only
   `not_configured` refuses now; a fixture answers with its state attached to the response, and a
   test asserts fixtures are never counted as live providers.
3. **A contradicting observation failed a command immediately.** A device that has not applied a
   command yet is indistinguishable from one that never will, and an early *failed* invites an
   operator to re-send a command that is about to succeed. Contradiction is now recorded as
   evidence and the deadline rules on it, producing three distinct outcomes instead of two.

### 5.4 Still not done, restated for the EXT cluster

The whole **map surface is unimplemented**: there is no 2D map, no layer rendering, no basemap, no
3D, no camera-map catalogue, no trajectory replay UI, no workspace restore. Everything above is the
type system and the refusal set beneath that surface, built so that when the map is drawn it cannot
draw a layer it has no right to show or a position it never measured. The UI slice is next, and the
provider configuration it needs does not exist yet either.
