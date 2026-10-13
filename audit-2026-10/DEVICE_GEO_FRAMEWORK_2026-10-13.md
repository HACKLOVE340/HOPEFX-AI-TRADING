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
| API routes served by the app | **1 239** canonical `/api/*` — 703 GET (56 %), 536 write (43 %); 2 417 with the `/api/v1/*` aliases; 2 533 method+path pairs in total | `core.router_registry.iter_api_routes(app.routes)` over the assembled application — the repository's own walk, run 2026-10-13 |
| The same surface counted from source | **1 034** decorators across **113** modules (`api/**/*.py`), of which **26** modules carry no write route | AST walk of `@router.<verb>` decorators, run 2026-10-13 |
| API routes, earlier figure | *1 101 — 625 GET, 476 write; 17 of 106 modules* | an ad-hoc AST walk whose script is not in this repository. **It is not comparable with either number above and is recorded as superseded.** Three instruments, three populations: decorators in `api/**` (1 034), routes the app actually serves (1 239), and that count including the v1 aliases (2 417). X14 in this audit's own reconciliation is the precedent — a route walk that measured the wrong population produced a finding ("0 of 206 citations resolve") that was entirely an artefact of the instrument. |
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
capability suite. The framework total was **177 tests across 8 files** at that commit. The operative slice below adds
three suites; the current total is stated in §7.3. `gate_evidence.py --check` reports 42/42/0 with
five further rows recording how these gates fail.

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

---

## 6. The four defects the owner reported

Each was reproduced first, fixed second, and is asserted by a test that fails without the fix. One
of them is instructive: **my own first fix was wrong**, and only running it showed that.

### 6.1 A rejected `play()` was swallowed

`frontend/src/hub/VizMarks.tsx` caught the promise from `el.play()` and returned `undefined`, under
a comment claiming the element's own error path covered the case. **It does not.** An autoplay-policy
refusal — the ordinary case when a browser declines to start media without a gesture — fires no
`error` event on the element at all; the rejected promise is the *only* signal. So a refused play
left the operator with a paused player and no explanation, and the comment made the omission look
deliberate.

The rejection is now rendered: a `role="status"` line naming the refusal (`NotAllowedError`,
`NotSupportedError`, `AbortError`, `SecurityError`) with a remedy per name, carrying
`data-play-refusal` so a test can assert the specific one, and cleared when the source changes.

**The fix that had to be fixed.** My first attempt landed the remedy table and the render but not the
state declaration or the catch, and the file threw `ReferenceError: playRefusal is not defined` on
render — 19 of 30 tests failed. The claim in session notes that this defect was "fixed" was false
until the tests were run against it. This is the audit's own rule in practice: *evidence that
resolves is not evidence that runs.*

### 6.2 The advertised extensions and the parser were two lists

`mediaSource.ts` advertised a hand-written list of extensions in one place and parsed a different
set in another, so `ico`, `ogg` and `mkv` were accepted by the parser and never advertised. Two
hand-maintained lists of one fact is the defect; the divergence is only its symptom.
`EXTENSION_KINDS` is now the single source, read twice — once by the parser, once to derive
`MEDIA_EXTENSIONS` — and the test asserts the *derivation* rather than the contents, so it keeps
holding when the list changes.

### 6.3 (0,0) is a real coordinate

`normalize_fix` refused a fix at latitude 0, longitude 0, treating it as the sentinel a defaulted
missing fix produces. It is not a sentinel: it is a position in the Gulf of Guinea, and refusing it
rejects a true measurement. Absence is now represented by `None` with the refusal
`no_coordinates_supplied`, and the two are asserted to be **different facts**, not merely different
codes — a missing fix and an out-of-range fix must not collapse into one message, because one is a
configuration problem and the other is a broken instrument.

### 6.4 An unknown cost rendered as a number

`maplayers.check_layer_budget` returned a numeric projection even when contributing layers had no
measured cost, so an unmeasured cost appeared as `0.0`, and a mix of priced and unpriced layers
produced a partial total labelled "estimated" — which reads as complete. Four states now exist and
are asserted separately: `NO_LIVE_LAYERS` (a real zero, because no subscription is open),
`MEASURED`, `INCOMPLETE` (some layers priced, some not → `projected_cost: None`) and
`NOT_MEASURED` (→ `None`). A partial sum is never presented as an estimate, and the response names
which layers contributed and which did not.

---

## 7. The operative layer: the platform can run things

The owner's instruction was to make the platform operative through the job runner. What was built
is that, and the limits are part of the design rather than a footnote.

### 7.1 The path

`devices/execution.py` adds three things:

| Piece | What it does |
|---|---|
| `Executor` protocol | `prepare` / `available` / `live_version` / `preflight` / `perform`. Three implementations: `FunctionExecutor` (callables, tests, in-process simulators), `JobRunnerExecutor` (the real one, over `ai/job_runner_client.py`), `RefusingExecutor` (the honest default when nothing is wired) |
| `Actuator` | `prepare → ownership → executor pre-flight → capability → authority → parameters → send → acknowledge → observe`. It computes its gates **itself**, from the registry, the grants and the executor's handshake, because a gate a caller can pass on the caller's behalf is not a gate |
| `OperationLedger` | Records how operations ended, per adapter. It has **no path into authorization** — it cannot promote a certification or influence a gate — and its own output says so |

`hopefx.job_runner` is a new adapter class certified `SERVICE_VERIFIED`, a rank added for exactly
this case: a platform service proves itself by answering a capability handshake rather than by
firmware, and dispatch matches the manifest's proof against the version the live service reports. A
runner that does not answer is `UNPROVEN`/`NOT_CONFIGURED`; one answering a different version is
`STALE_PROOF`, with both versions named. The manifest's job-type allowlist is **read from
`RunnerJobRequest.model_fields` at import time**, so it cannot drift from the contract it calls and
cannot widen it; `environment: paper`, `network: disabled` and the 900 s cap are the runner's own and
are not touched here.

Two refusals were added to `dispatch.py` — `NO_EXECUTOR` and `APPROVAL_REQUIRED` — and both are
injected **before** the action is proposed. The first attempt injected them afterwards and produced a
record that read `SENT` for work that was never sent; a state field an operator learns to distrust is
worse than no state field.

### 7.2 The surface

`api/devices.py` — 8 routes, every one classified in `ai.policy.roles.py`. Reading the inventory, the
catalog, capability states, the action ledger and the ledger summary is `VIEW` (admin). Submitting a
job and cancelling one are `EXECUTE`: **superadmin with a 2FA-verified token**, on the same reasoning
that made executing an AI proposal superadmin-only. Endpoint names carry a `device_` prefix because
the capability map is keyed by function name and `cancel`/`submit` already belonged to other modules —
an endpoint classified by another module's row is an endpoint with no declared authorization that
*looks* classified.

Behaviour, all asserted through HTTP: an unconfigured deployment answers **503** and names the two
environment variables to set; a missing or blank approval reference is **409**
`approval_reference_required`, with nothing submitted; a job type outside the contract is **409**
`parameters_invalid` naming the accepted set; a version the deployment was not proven against is
**409** `proof_invalidated_by_firmware` naming both versions; a job the runner reports succeeded
completes on that observation; a job still running at the deadline returns **unknown**, with the note
saying it was not cancelled.

`frontend/src/pages/superadmin/DevicesSection.tsx` is the tab: KPI tiles by evidence class, the live
operative catalog, the job form, the action table with the dispatcher's own sentence per row, and a
per-adapter list of operations, authority, required parameters and limitations. Three properties are
tested: an unconfigured deployment renders the remedy and **no submit control**; submit is disabled
until an approval reference exists and is then armed through a dialog; a 409 renders the backend's
refusal with its gate, state and reason.

### 7.3 Executed evidence

| Suite | Tests | What it proves |
|---|---|---|
| `tests/unit/test_operative_execution.py` | 29 | The loop completes only on an observation; gate order; ownership before capability; the allowlist read from the runner's model; approval mandatory; unknown ≠ failed; the ledger cannot authorize |
| `tests/unit/test_devices_operative_api.py` | 27 | Every endpoint classified; acting is superadmin+2FA and reading is not; refusals land before the send; route reachability over HTTP through the real app with the catch-all control; the ledger's own disclaimer |
| `tests/unit/test_location_and_map_contracts.py` | 52 (5 new) | The (0,0) correction, absence vs out-of-range, the four cost states |
| `frontend/src/test/operative_surface_contract.test.tsx` | 9 | The panel's honesty properties: no submit control when unconfigured, no submission without an approval reference, a 409 rendered as its gate and reasons, `unknown` never rounded to failed, the operation record stating it authorizes nothing, and cancellation offered only for a job in flight |
| `frontend/src/test/hub_media_depth.test.tsx` | 30 (3 new) | The extension derivation and the refused-play display |

Totals: **223 backend tests across the eight device/location/map files** plus **29** operative and
**27** API tests — 279 in the touched backend suites, all passing; **3 403 frontend tests across 243
files**; `tsc` clean; `vite build` succeeds with the new page in the graph.

**Five injected defects, all detected, tree verified byte-identical afterwards (sha256):** completing
without an observation; removing the approval pre-flight; downgrading the acting endpoint's auth;
removing the router from `core/router_registry.register_routers` (the reachability test then answers
the catch-all's 404); and restoring the hand-written extension list.

### 7.4 What this does not claim

1. **No persistence.** The registry, the grants, the dispatcher's action store and the ledger are
   in-process. The runner keeps its own job records, and a job id can be re-read from the runner
   after a restart, but the platform's view of "what was operated" is rebuilt from scratch. That is
   why the ledger's summary says so in its own payload rather than implying a history (F-52).
2. **One executor, one runner.** The operative path is the platform's bounded job runner: reports,
   backtests, walk-forward, Monte Carlo, the test suite and the docs gate. Nothing here can order,
   close, transfer or configure anything, and no fake `device_id` in `/api/devices` accepts an order.
3. **Nothing drives a vehicle.** The motion gate is unchanged: a simulated rover is refused with all
   six missing safety items named. The owner's "car retrieves itself from far away" remains
   **unsupported**, not buildable here, and no API was added that suggests otherwise.
4. **The 8 routes are reachable, not deployed.** Reachability is asserted against the assembled app
   in-process. Whether the deployment this branch would produce is configured with a runner is an
   environment fact, and the catalog answers it honestly at run time.

---

## 8. Repairs made while verifying (pre-existing, not introduced here)

Running the repository's own blocking controls turned up four red gates. They were red **before** this
work — verified by running each against a pristine worktree of the previous commit — and each is
fixed rather than recorded:

| Control | State found | Repair |
|---|---|---|
| `frontend_emoji_ratchet` | 4 characters in `hub/VizMarks.tsx`: the media transport controls were glyphs that cannot inherit `currentColor` | Lucide SVGs (`Play`, `Pause`, `Volume2`, `VolumeX`); accessible names unchanged; the ratchet scans comments, so the new comment names the old characters rather than quoting them |
| `frontend_size_ratchet` | 1 283 unreachable sizes against a baseline of 1 275 — the record-level "Inspect" links added earlier used `px-2 py-1`, `mr-1` | Converted to the repository's own tokens (`px-chip-x`, `py-chip-y`, `mr-s1`); count back to 1 275. The baseline was **not** raised: eight sites were converted |
| `test_one_declaration_of_the_frontend_artifact` | The committed build output (`static/`) had `index.html` but no `assets/` | Rebuilt from source (`npx vite build`); `static/` is gitignored, so the artifact is regenerated, not committed |
| `gate_package_ownership` | `devices/` was never registered; `persistence/` and `migrations/` were unregistered too; 23 violations in total | `devices` registered with its real edge (`ai` only) and forbidden importers (`brokers`, `execution`, `risk`, `strategies`, `backtesting`) so a device adapter cannot reach an order; the other two packages registered **as measured** with the open question logged as **F-53** rather than blessed silently |

`gate_package_ownership` now exits 0.

## 9. Measurement status (the owner's "measure everything")

Measured this turn, with the instrument named: the live route population (§1.1), the package-import
graph and its violations, the four ratchets, the artifact declaration, the gate ledger (42/42/0), the
doc metrics (13 documents / 39 figures / 0 drifted), the test populations above, and the five
injected defects. Not measured, and therefore not claimed: live runner behaviour outside the fixture
boundary (there is no deployed runner in this repository to measure), any physical device, any vendor
service, render-level colour contrast for the new tab (the colour ratchet covers literals, not
rendered pixels), and the platform's behaviour under a real operator's concurrent use.

## 10. A defect class, swept instead of read (2026-10-13)

Reading finds what a reader thinks to look for. The `ai/jobs/runner.py` defect below was found by
sweeping for its *class* — a name a module uses and never defines, which raises only when that line
runs — and the sweep found nine more sites in three other files, two of them mine.

**Instrument:** `ruff check --select F821`, excluding `.venv, node_modules, static, frontend,
audit-2026-10`, run with the virtualenv's interpreter. **Population: 2 502 files examined.**
**Result when the sweep first ran: 11 findings in 4 files. Result now: 0.**

| # | Site | What it actually did | Repair |
|---|---|---|---|
| 1 | `ai/jobs/runner.py:71` — `os.getenv` with no `os` import | `get_runner()` is the single entry point for the AI job runner and `configured_max_concurrent()` is called inside it, so **every** call raised `NameError` and the whole job-runner surface could not start. Measured live: `RAISES: NameError name 'os' is not defined`; 4 tests red in `tests/unit/test_concurrent_ai_jobs.py` on the untouched tree. | `import os`. Verified live: capacity reads 4 by default, `8` from `HOPEFX_AI_MAX_CONCURRENT`, and falls back to 4 for `99` and for garbage; a job submitted through `get_runner()` ran to `succeeded` and returned its result. 21/21 in that suite. |
| 2 | `ai/memory/tiers.py:187–213` — `tenant_id`, `scope`, `version` referenced in `remember()` but never parameters | `remember()` is the AI's only memory write door: every call raised `NameError`, so **no conversation, notification or department memory was ever stored** — while the route-facing callers caught the exception by design ("a memory outage never turns into a chat outage"), which is precisely why nobody saw it. **54 tests across 7 operator-memory suites were failing**, 47 on this single root cause. | The three are parameters now, validated as the body already validated them, recorded on the entry with the defaults the module's own reader already fell back to (tenant = operator, scope = tier/session, version = `MEMORY_ENTRY_VERSION`), plus `content_digest(value)` so a later edit is detectable. **125/125 in those suites.** |
| 3 | `brokers/oanda_paper_clock.py:210` — `stored_account`, and behind it a second defect in the same guard | The "already running, do not overwrite" branch of `maybe_start` read a name that does not exist, so on the path a restarted qualified deployment takes the guard raised instead of preserving the 30-day clock. **Repairing that exposed the one behind it:** the *unverified*-stamp branch discards the stamp so the clock restarts, but left the discarded stamp's `started_utc` in scope — and `live_gate_opens` is that timestamp plus the target, so a seed file or a hand-edited stamp **opened the live gate on the day it was written**. The same guard was also duplicated verbatim, logging its warning twice. | The log reads the account from the stamp it is refusing to overwrite — masked, as the stamp stores it — the discarded stamp's start time is discarded with it so the clock restarts from the connection, and the duplicated guard is one guard. Measured: `test_oanda_paper_clock_full.py` was **4 failed / 32 passed on the untouched tree, 1 failed / 35 passed after the name repair, 36 passed now**. |
| 4 | `devices/execution.py:961` — `Iterable` (mine) | Latent: a quoted annotation, so it would have failed only under `get_type_hints()`. | Imported from `typing`. |
| 5 | `tests/unit/test_one_declaration_of_the_frontend_artifact.py:298` — `subprocess` (mine) | Latent: the name appears in an annotation whose import was function-local, so it worked by the accident of the quotes. | Imported once, at module scope. |
| 6 | `examples/generate_proof_artifacts.py:383` | Not a name error but a malformed `# noqa` directive, which ruff warns about and which therefore suppressed nothing in the tooling that validates the rest of the file. | The reason moved to its own comment line; the directive takes a code. |

**The contract for #2 was not invented — the repository already stated it.**
`tests/unit/test_memory_provenance.py::test_memory_tier_entries_receive_migration_safe_provenance`
asserts `entry["tenant_id"] == operator`, `entry["scope"] == "episodic:operator"`,
`entry["version"] == "memory-v1"` and `entry["digest"] == content_digest(entry["value"])`, and the
reader (`rows_to_envelopes`) already fell back with the same three expressions. One declaration was
added for the version string and both sides use it.

**The control, so the class cannot come back:**
`tests/unit/test_no_module_uses_an_undefined_name.py` runs the same sweep and asserts zero findings,
asserts the sweep examined at least 2 000 files (so a broadened exclude cannot read as clean), and
demonstrates on a scratch file that the same invocation reports F821 for a name nobody defined.
**Injected-defect evidence:** the three new tests were copied into the pristine worktree at
`2c44b25`, where they fail — the sweep on the 11 real findings, both clock tests on the `NameError`,
alongside the repository's own provenance test failing for the same reason.

**The pre-existing red pair, fixed rather than carried (F-56).**
`tests/unit/test_capability_screen_triage.py` failed 2 of 11 in *both* trees. The cause was neither
the rows nor the tests but the instrument: `scripts/capability_callers.py` searched every file
ripgrep could read, so a symbol named in a **Markdown document counted as a production caller**.
`docs/**` was excluded from the beginning; `audit-2026-10/**` was not — and the audit documents name
the very symbols under review. Measured by running the sweep both ways over the same tree:

| What may count as a caller | Rows flagged |
|---|---|
| any file ripgrep can read (what it did) | **0** |
| source only (what it does now) | **23** |

A screen whose entire output was cleared by its own subject matter is the one failure mode it was
written to prevent, and it is the same class as this screen's own earlier defect, recorded in its
tests: documenting the triage put three symbols into its own docstrings and three rows silently left
the flagged list. The sweep now searches source only — `*.py`, `*.ts`, `*.tsx`, `*.js`, `*.jsx`,
`*.mjs`, `*.cjs` — and it still finds the control symbol in 19 files, so the scope did not starve it.
`test_capability_screen_triage.py` is **11/11**; `test_capability_callers.py` is **14/14**, with three
new tests that pin the property: a fixture proving Markdown neither adds a caller nor hides one (and
that a `.ts` file still counts), the named row staying flagged, and the sweep asserting it flags
*something*. **All three fail on the untouched tree** — the third because the screen really did flag
nothing there.

## 9. Measurement status (the owner's "measure everything")

Measured this turn, with the instrument named: the live route population (§1.1), the package-import
graph and its violations, the four ratchets, the artifact declaration, the gate ledger (42/42/0), the
doc metrics (13 documents / 39 figures / 0 drifted), the test populations above, and the five
injected defects. Not measured, and therefore not claimed: live runner behaviour outside the fixture
boundary (there is no deployed runner in this repository to measure), any physical device, any vendor
service, render-level colour contrast for the new tab (the colour ratchet covers literals, not
rendered pixels), and the platform's behaviour under a real operator's concurrent use.

## 10. A defect class, swept instead of read (2026-10-13)

Reading finds what a reader thinks to look for. The `ai/jobs/runner.py` defect below was found by
sweeping for its *class* — a name a module uses and never defines, which raises only when that line
runs — and the sweep found nine more sites in three other files, two of them mine.

**Instrument:** `ruff check --select F821`, excluding `.venv, node_modules, static, frontend,
audit-2026-10`, run with the virtualenv's interpreter. **Population: 2 502 files examined.**
**Result when the sweep first ran: 11 findings in 4 files. Result now: 0.**

| # | Site | What it actually did | Repair |
|---|---|---|---|
| 1 | `ai/jobs/runner.py:71` — `os.getenv` with no `os` import | `get_runner()` is the single entry point for the AI job runner and `configured_max_concurrent()` is called inside it, so **every** call raised `NameError` and the whole job-runner surface could not start. Measured live: `RAISES: NameError name 'os' is not defined`; 4 tests red in `tests/unit/test_concurrent_ai_jobs.py` on the untouched tree. | `import os`. Verified live: capacity reads 4 by default, `8` from `HOPEFX_AI_MAX_CONCURRENT`, and falls back to 4 for `99` and for garbage; a job submitted through `get_runner()` ran to `succeeded` and returned its result. 21/21 in that suite. |
| 2 | `ai/memory/tiers.py:187–213` — `tenant_id`, `scope`, `version` referenced in `remember()` but never parameters | `remember()` is the AI's only memory write door: every call raised `NameError`, so **no conversation, notification or department memory was ever stored** — while the route-facing callers caught the exception by design ("a memory outage never turns into a chat outage"), which is precisely why nobody saw it. **54 tests across 7 operator-memory suites were failing**, 47 on this single root cause. | The three are parameters now, validated as the body already validated them, recorded on the entry with the defaults the module's own reader already fell back to (tenant = operator, scope = tier/session, version = `MEMORY_ENTRY_VERSION`), plus `content_digest(value)` so a later edit is detectable. **125/125 in those suites.** |
| 3 | `brokers/oanda_paper_clock.py:210` — `stored_account`, and behind it a second defect in the same guard | The "already running, do not overwrite" branch of `maybe_start` read a name that does not exist, so on the path a restarted qualified deployment takes the guard raised instead of preserving the 30-day clock. **Repairing that exposed the one behind it:** the *unverified*-stamp branch discards the stamp so the clock restarts, but left the discarded stamp's `started_utc` in scope — and `live_gate_opens` is that timestamp plus the target, so a seed file or a hand-edited stamp **opened the live gate on the day it was written**. The same guard was also duplicated verbatim, logging its warning twice. | The log reads the account from the stamp it is refusing to overwrite — masked, as the stamp stores it — the discarded stamp's start time is discarded with it so the clock restarts from the connection, and the duplicated guard is one guard. Measured: `test_oanda_paper_clock_full.py` was **4 failed / 32 passed on the untouched tree, 1 failed / 35 passed after the name repair, 36 passed now**. |
| 4 | `devices/execution.py:961` — `Iterable` (mine) | Latent: a quoted annotation, so it would have failed only under `get_type_hints()`. | Imported from `typing`. |
| 5 | `tests/unit/test_one_declaration_of_the_frontend_artifact.py:298` — `subprocess` (mine) | Latent: the name appears in an annotation whose import was function-local, so it worked by the accident of the quotes. | Imported once, at module scope. |
| 6 | `examples/generate_proof_artifacts.py:383` | Not a name error but a malformed `# noqa` directive, which ruff warns about and which therefore suppressed nothing in the tooling that validates the rest of the file. | The reason moved to its own comment line; the directive takes a code. |

**The contract for #2 was not invented — the repository already stated it.**
`tests/unit/test_memory_provenance.py::test_memory_tier_entries_receive_migration_safe_provenance`
asserts `entry["tenant_id"] == operator`, `entry["scope"] == "episodic:operator"`,
`entry["version"] == "memory-v1"` and `entry["digest"] == content_digest(entry["value"])`, and the
reader (`rows_to_envelopes`) already fell back with the same three expressions. One declaration was
added for the version string and both sides use it.

**The control, so the class cannot come back:**
`tests/unit/test_no_module_uses_an_undefined_name.py` runs the same sweep and asserts zero findings,
asserts the sweep examined at least 2 000 files (so a broadened exclude cannot read as clean), and
demonstrates on a scratch file that the same invocation reports F821 for a name nobody defined.
**Injected-defect evidence:** the three new tests were copied into the pristine worktree at
`2c44b25`, where they fail — the sweep on the 11 real findings, both clock tests on the `NameError`,
alongside the repository's own provenance test failing for the same reason.

**Pre-existing red pair, carried rather than fixed here.**
`tests/unit/test_capability_screen_triage.py` fails 2 of 11 in *both* trees — measured identically in
`/tmp/pristine`, so it is not caused by this work. Both failures concern one row
(`perf.bounded_concurrency` / `DEFAULT_MAX_CONCURRENT`) reporting `module_reached=True` with
`uncalled=False` where the tests assert `uncalled is True`. Both readings make sense, so which is
wrong is a question about that screen rather than about this class; it is recorded in the backlog as
**F-56** with the evidence instead of being folded in.
