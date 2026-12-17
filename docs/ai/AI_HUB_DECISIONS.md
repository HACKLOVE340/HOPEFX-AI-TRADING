# AI Hub — decisions of record

Decisions taken against **AI Hub Institutional Master Architecture &
Implementation Specification v1.0**. Recorded here rather than left in chat,
because §30 requires each phase to report what was decided and why, and a
decision nobody can find is a decision that gets re-litigated.

Add to this file; do not rewrite it. A superseded decision keeps its entry and
gains a note.

> **Current-navigation note (2026-12-11):** This is a historical decision log,
> not a current UI specification. Its Hub-as-primary-interface language does not
> describe a current page: the owner accepted one real page per sidebar row and
> retired hub pages in [ADR 0073](../decisions/0073-one-sidebar-entry-is-one-page-grouped-navigation-replaces-the-hubs.md).
> Read `docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md` for current route and
> navigation conventions. This note does not alter the historical decisions or
> change any route guard or permission.

---

## D0 — Confirmed authority and AI surface hierarchy

**Decided by the user: the human owner/superadmin is the ultimate authority.**
AI Hub is the platform coordinator and primary interface. AI Core is a backend
capability, model, and evidence service that feeds the Hub. AI Assistant is one
conversational interface presented through the Hub and backed by Core.

This decision changes terminology and ownership descriptions only. Existing
routes, authentication, authorization, and permissions remain unchanged; no AI
component receives a new ability to approve, execute, or grant access.

> **Note, 2026-10-18 — partly superseded by D5.** The sentence "AI Assistant is
> one conversational interface presented through the Hub" no longer describes
> access. The AI Hub is open to the Super Admin alone, and the AI Assistant is a
> trader and user surface at `/ai-assistant`. The terminology above stands.

## D1 — The five capabilities §3 says exist but do not

**Decided: build them. There is no second prototype to merge.**

§3 lists these as existing and therefore to be preserved: particle field,
cognitive stream, neural engine, sleep monitor, GPU monitoring. An audit of the
whole repository — not only the frontend — found none of them.

What *does* exist, and is preserved rather than rebuilt: the holographic stage
(`frontend/src/index.css:230-239` — two counter-rotating orbital rings, a
scan-line overlay, a projection glow, a 3D perspective and a reduced-motion
guard), the aggregating console (`useAICommandCenter.ts`, nine live sources
with per-source degraded tracking — counted, not remembered; it was described
here as six, and as *multi-display*, which it is not: nothing spans a second
physical screen), the camera (`VisualIntelligenceWorkspaces.tsx`),
voice (`hooks/useVoice.ts`), and real model/spend/drift telemetry.

The five absent capabilities are registered in `ai/hub/capabilities.py` with a
note recording the discrepancy, so they cannot be silently dropped:

| Capability id | Lands in |
|---|---|
| `presence.particle_field` | Phase 1 |
| `legacy.cognitive_stream` | Phase 2 |
| `legacy.neural_engine` | Phase 4 |
| `legacy.sleep_monitor` | Phase 4 |
| `telemetry.host` | Phase 4 |

---

## D2 — Where the Hub lives

**Revised. Superseded the same day, by the owner, before anything shipped.**

The first reading of §4 built a separate `/hub` route that login landed on. The
owner's correction: *"Did you build a new one? Let's use the existing page."*
That is right, and the first attempt was wrong in a way worth recording — it
produced a second AI screen beside the AI screen, which satisfies §4 on paper
and defeats it in practice.

**Decided: the presence is the AI Core page's first tab.** Not a new route.

* `AICore` opens on `Presence` for the Super Admin. The `VITE_HUB_ENABLED` flag does not
  change this, because no page reads it (owner decision 6, `docs/ai/OWNER_DECISIONS_2026-10-25.md`).
* Its six existing tabs — Workbench, Overview, Model chain, Spend, Calls,
  Governance — are untouched and one click away.
* With the flag off it opens on Overview, exactly as it always did.
* No route was added, moved or removed. `pages/Hub.tsx` and the `/hub` route
  were deleted before they shipped.

A comment in `AICore.tsx` used to say that promoting a different tab "changes
what this page IS" and was the owner's call rather than one to slip in with a
feature. It was, and it has been made.

### Superseded: a new route the login lands on

The original entry read: *"a new route the login lands on. The 85 existing
routes stay."*

§4 requires the AI Hub to be the primary interface rather than a permanent
dashboard. The minimum change that satisfies it without deleting anything is to
place the Hub presence on the existing route, not to remove the rooms behind it.

* The Hub becomes the post-login destination.
* Every existing route stays reachable and unchanged.
* Existing pages become *surfaces the Hub can summon* (§8) as well as routes.
* The change ships behind a feature flag, per §30-I, so the previous landing
  page is one flag away for the life of the rollout.

Nothing is deleted. `AICore` in particular is preserved as the AI Core
capability/model/evidence governance and observability surface — §29 requires
that agent workflows be auditable, and that page is where an operator reads the
audit. It is not the Hub's authority or primary-interface role.

---

## D3 — Voice

**Decided: the AI gets its own consistent voice. Local synthesis first,
a hosted provider as the upgrade.**

The high-quality path already exists and is wired: `api/voice.py` serves
`POST /api/voice/tts` and `/stt` behind auth and a quota, with ElevenLabs or
OpenAI for synthesis and Whisper for recognition, and `useVoice.ts` already
probes `/voice/status` and falls back to Web Speech when no key is configured.
So this is a configuration decision, not a build.

The reason for choosing is **identity, not fidelity**. Web Speech uses whatever
voice the operating system provides, so the AI currently sounds like a different
person on every machine and has no voice of its own. A single synthesis source
gives it one.

The second reason is **privacy**. This assistant reads balances, positions and
risk limits aloud. Local synthesis means those sentences never leave the host.

| Route | Cost | Identity | Where the text goes |
|---|---|---|---|
| Local neural TTS on the VPS | free after setup | one voice, consistent everywhere | nowhere |
| ElevenLabs (`ELEVENLABS_API_KEY`) | metered | a chosen or cloned voice id | the vendor |
| OpenAI (`OPENAI_API_KEY`) | metered, cheaper | six presets | the vendor |

Local first; the hosted providers stay one environment variable away and the
code path is already written. Neither blocks Phase 0, and both land in Phase 1.

Open: whether the VPS can run a neural TTS model at acceptable latency.
`scripts/vps_capability_report.py` answers that and has not been run against the
production host.

---

## D4 — Sync or async: the AI into the app, or the app into the AI?

**Decided: both, asymmetrically. Reading is total and synchronous.
Writing is narrow and asynchronous.**

The question was posed as a choice between two directions. It is not one — the
two directions have different risk profiles, and giving them the same design is
what produces either a blind assistant or a dangerous one.

### App → AI (what the AI can see): total, synchronous, derived

The AI sees the platform **whole**, and sees it by construction rather than by
what somebody remembered to wire. `ai/hub/app_surface.py` derives the catalogue
from the live route table on every call:

| Measured | |
|---|---:|
| Capabilities visible | **2,234** |
| Product areas | **88** |
| Reads / writes | 1,266 / 968 |
| Invokable from the AI | **0** |
| Tools registered on the bus | 17 |

A hand-maintained list of those would be wrong within a day, and wrong in the
direction nobody notices: nothing fails, the AI is simply ignorant of a feature
that shipped last week. Adding a router tomorrow makes it visible with nobody
editing anything.

This is synchronous because it is a read of an in-process data structure —
22 ms, no I/O, no vendor. Making it async would add a failure mode to something
that cannot fail.

**One detail is load-bearing.** The walk uses
`core.router_registry.iter_api_routes`, never `app.routes`. Starlette no longer
flattens an included router's routes onto `app.routes` at `include_router()`
time, so the naive read finds 1,105 routes where the real table has 2,249 —
**half the platform, missing silently**. A catalogue that reported half the
product and said nothing would be worse than none.

### AI → App (what the AI can do): narrow, asynchronous, gated

Everything the AI can actually *do* stays behind `ai/tools/bus.py` — 17 tools,
each with a fail-closed permission gate, shadow mode for writes, and a live-mode
switch that is off by default.

**Discovery is not capability.** Knowing that `POST /api/orders/advanced/oco`
exists must not mean the AI can submit one. So `summary()` reports `visible` and
`invokable` as two separate numbers and never one: merging them is exactly how a
map becomes a menu. Today every one of the 968 writes is visible and
unreachable, and that is the correct state, not a gap.

The `invokable` flag is decided by **object identity** — a route is reachable
only when its endpoint function *is* a registered bus handler. Name-matching
would be a guess ( `place_order` the route vs. `markets_execution.shadow_place_order`
the action are unrelated objects sharing a word), and a guess in this direction
marks a write callable that is not.

### Why the catalogue reaches the planner and not just an endpoint

Derived correctly, exposed on `GET /api/ai-core/capabilities/app`, and read by
nothing that makes a decision — that is a control nobody runs, which is defect
class F176 in this repository. So `LoopContext.platform_context` carries what
the platform can do *about the current goal* into `ai/agent/loop.py`.

It is a **separate field from `permitted`**, deliberately. `permitted` is what
the planner may choose; `platform_context` is what exists. A planner that treats
a line it saw as callable is refused by the allowlist before anything reaches
the bus — asserted in `test_seeing_a_route_is_not_permission_to_call_it`.

It is also **bounded to 12 rows**, because 2,234 do not fit in a prompt and a
truncated prefix would hide whole areas silently. The search that picks those 12
drops stopwords: scoring every word of three letters or more made "check the
current drawdown against risk limits" match **850 of 2,234 routes**, since
"current" appears in a third of the docstrings here. A result set that large is
the same as no result set. This repository shipped that exact defect once
already, in `Scene.resolve`, where "nothing like this" matched a panel titled
"gold price **this** session".

### What this costs

The catalogue carries path, method, mode, area, auth and the first line of the
docstring — no request bodies, no parameter schemas, no examples. A catalogue
that quoted request models would eventually quote one with a credential field
name and a sample value. The defence is structural: `AppCapability` has exactly
eight fields, and a test fails if a ninth appears.

---

## Phase I3 — wiring a pointer is not shipping a camera

### The decision: pointer input gets its own rows, `vision.*` stays staged

§18's `vision.gesture` and `vision.pointing` had notes splitting them honestly
into a built half and a camera half. The built halves — `recogniseGesture` and
`pointingAt` — turned out to be imported by **nothing outside their own tests**.
Dead controls, in my own work, in the file whose docstring warns about exactly
that.

Wiring them raised the tempting question: does that make the two `vision.` rows
live? No. Every other row in §18 is camera-derived — scene understanding,
capture indication, frame retention, source selection — and `vision.` means
vision. A pointer swipe is not vision.

Marking those rows live for pointer input would be **renaming the capability to
fit what was built**. That is precisely the move that had `agents.system`
pointing at `platform_engineering`, and left §11 reporting twelve agents with
eleven present. The registry only means something if the id constrains the
evidence rather than the other way round.

So: two new ids, `input.pointer_gestures` and `input.pointing_resolves`, and the
`vision.` rows keep their staged state with only the camera half named. Their
notes now point at the new ids, so "staged" cannot be misread as "nothing here
works".

### What is NOT being decided here

The camera halves need a hand/body landmark model this repository does not
carry. Adding one is a **supply-chain decision for the owner** — a new
dependency, pulled into a money-moving platform, shipping a model. That belongs
to the owner, not to a phase that happened to be nearby.

### Only reversible actions are bound to a gesture

`gestures.ts` argues in its own docstring that on a trading screen a wrongly
recognised swipe moves a panel somebody was reading. The answer is that no
gesture removes anything: a swipe moves FOCUS, a long press PINS. Both are
reversible and both are already reachable by other means. Nothing closes a
panel, leaves the plane, or touches an order — and a source-scanning test holds
that, so a later edit cannot add one quietly.

The recogniser's own refusal is what makes this safe, and it is re-asserted at
the call site: a movement that is not clearly anything returns null and does
nothing at all. It never wraps, on the same grounds as `resolveReference` — a
reference that wrapped would move an operator's attention to the far side of
the plane, which is the opposite of what they asked for.

### The bound belongs where the recogniser is, not where the events are

A pointer held down emits a move per frame, so an unbounded track is a
user-driven allocation with no ceiling. `appendPoint` caps it, and lives in
`gestures.ts` because that is where the code that says *what is actually read*
lives — the recogniser reads only the first point and the last one.

Which point to drop is the real decision. A ring buffer dropping the **oldest**
is the obvious implementation and is wrong here: the first point is what a swipe
is measured from and what `pointingAt` hit-tests against, so dropping it
silently changes which panel a gesture meant. Injected, it does not degrade
gracefully — recognition fails outright. The cap therefore replaces the
**newest** point once full, keeping both ends exact.

### One focus, read by everything

Adding gesture focus without repointing `place()` gave the plane two notions of
focus at once: the ring followed the swipe while the layout went on enlarging
the operator's original selection. `shownFocus` is now declared above the
placement memo and feeds it, so there is one answer to "which surface is
focused" and everything downstream reads it.

---

## Phase I4 — a bound that is three bounds, and a limit of the registry

### Depth alone is not the bound

Three failure modes, enforced separately because each is invisible to the
others: **depth** (A→B→C for ever), **fan-out** (500 children, all at depth 1,
every one inside the depth limit), and **total descendants** (depth 4 by
fan-out 8 exceeds neither and is 4,680 nodes). Each of the three tests satisfies
the other two bounds comfortably — the only way to show a bound is doing work
rather than riding behind a stricter neighbour.

### Where the bound lives, and what it does when it fires

At **creation**, on `TaskGraph.add()`'s own argument: creation is the last moment
at which nothing has happened yet. After it, the model call is paid for.

When it fires it **refuses the child and keeps the tree**. Failing the whole
tree would discard finished work that was already paid for — wasting exactly the
spend the bound exists to protect. The refusal is recorded with the bound that
caused it, because a silently dropped child is a plan that ran differently from
the plan that was written.

### Fail-closed means an unknown parent is refused, not adopted

A node presenting a parent the ledger has no record of would, if admitted as a
fresh root, receive a whole new budget — which is precisely what a runaway
needs. `open_root()` is the only way a tree begins.

### A grant crosses the process boundary, because a ledger cannot

The child's ledger is empty, so it is handed a `grant` and seeded with exactly
that. The parent is charged `1 + grant` **in full**: charging only for the child
would let two siblings each be handed the remaining budget and each spend it.
The default grant is zero — delegation does not propagate unless somebody said
so in the call that created the child.

### What the capability registry cannot check

`run_isolated` was imported by nothing outside its own tests, and I marked
`stack.agent_runtime` **live** anyway — a dead control inside the work that
closed a row about isolation, written two commits after the Phase I3 note about
finding exactly this in my own work.

`verify()` resolves an evidence locator. It has no opinion about whether
anything imports it, so a row can be live, resolve cleanly, and point at code
nothing calls. That is a real limit of the anti-omission mechanism, and writing
it down here is the only thing that stops it being rediscovered a third time.
The registry answers *does the evidence exist*; it does not answer *does
anything run it*.

### A concurrency test that passed without the lock

Two versions of it did. `admit` runs so few bytecodes between reading the child
count and incrementing it that sixteen threads never landed in the window, even
with the switch interval at a microsecond — so the test passed whether or not
the lock was there, which is a test of nothing.

The fix was to widen the window where the race actually is, with a bounds
stand-in that releases the GIL inside the fan-out check. Under it the unlocked
ledger admits 15 children against a limit of 8. The lesson generalises: a
concurrency test that has never been run against the unsynchronised version is
not evidence that synchronisation is needed.

---

## Phase I5 — answering "does shipping the model spoil things"

### It does, and not for the reason I had been giving

I had recorded §18's camera halves as blocked on a **supply-chain decision for
the owner**. Asked to settle it, I checked, and that framing was half an excuse:
npm is reachable and `@mediapipe/tasks-vision` is one install away.

The real obstacle is smaller and harder. **There is no camera in the environment
this was built in.** Installing a two-megabyte runtime and an eight-megabyte
model into a platform that moves money, and never executing either once, is
committing code on faith. That is the thing `verification-before-completion` and
"prove by execution, not by reading" exist to stop, and it is not a rule to
suspend because a row is nearly closed.

So the decision is: **ship everything except the model.** The gap is now one line
of deployment configuration wide, and it is named in both registry notes rather
than described as a blocker.

> **Reversed 2026-09-09.** The reason above was a single falsifiable claim —
> "never executing either once" — and it was not re-checked before being written
> down. Chromium serves a video file as a webcam
> (`--use-file-for-fake-video-capture`), so a camera was available the whole
> time; what was missing was the idea, not the hardware. `npm run prove:hands`
> now runs the real detector against MediaPipe's own photograph of a hand and
> drives the full chain off a fake device. The model is fetched at deploy time
> rather than committed, which also answers the cost half nobody had costed:
> 7.8 MB does not enter the history, and the runtime is a dynamic import so it
> does not enter the main bundle either.
>
> A decision recorded as settled is the hardest kind to re-examine, which is
> exactly why this one sat for two phases. See MASTER_OUTSTANDING §E21.

### A hand is a source, not a second pipeline

`trackFromHands` produces the same `TrackPoint[]` that `recogniseGesture` has
read since Phase E2. Building a camera pipeline beside the pointer one would
give the console two ways to decide what a swipe is, and they would eventually
disagree — the same argument that put one `shownFocus` in `PresenceStage` rather
than two notions of focus.

### The model comes from this origin or not at all

The vendor's documentation hands you a `storage.googleapis.com` URL to paste
into a constructor. `resolveModelUrl` refuses it. A trading console fetching a
model from a third party on the operator's behalf is a runtime dependency on a
host nobody here controls, in front of a feature, and a signal to that host every
time this desk opens its console. Self-hosted or absent — and refused *loudly*,
because a model that silently failed to load would present as `unsupported` and
send somebody hunting a browser problem.

### Four states, and undefined consent is refusal

`unconfigured`, `unsupported`, `unpermitted`, `measured`. Collapsing them is §22's
rule broken where it matters most: an operator whose camera gesture does nothing
needs to know which one, because "not working" sends them looking for a hardware
fault that is not there.

Consent is the inversion: undefined is **refusal**, never permission, per §25.

### Three phases, three of my own tests that could not fail

Worth recording as a pattern rather than three incidents:

* **I3** — three pointer tests each fired an event before asserting, so the
  initial `unknown` state was never checked and starting at `'mouse'` passed
  them all.
* **I4** — two versions of a concurrency test passed with the lock removed,
  because `admit` runs too few bytecodes between read and increment for threads
  to land in the window.
* **I5** — the consent test passed while consent was granted to everybody,
  because with `receiving` unset the *next* check returned the same state.

The shape is identical each time: **an assertion that a second code path can
also satisfy.** A test only proves the branch it can distinguish, and the only
way to find that out is to inject the defect and watch. Every one of these was
found by injection and none by reading.

---

## Phase I6 — 3D is not WebGL, and a third dimension has to earn its place

### Two things the old note confused

It said "only canvas2d is implemented", which describes what exists rather than
naming a blocker. **The dimension is in the data and the projection, not in the
API that rasterises the triangles.** A mesh painted back to front onto SVG
polygons is real 3D: painter's ordering *is* the depth buffer, which is exactly
why it needs no GPU and no dependency.

WebGL stays honestly unavailable in `projection.ts`, because no GPU-backed
context has been proven here. It is an **acceleration path**, and it no longer
holds the capability hostage.

### The spec clause is a constraint, so it is enforced

"Where they aid understanding" is in the spec text, and `warrants3D` refuses more
often than it accepts. On a trading screen a gratuitous third dimension costs
occlusion (a peak hides the trough behind it, and the hidden value is the one
somebody needed), foreshortening (equal magnitudes read as different), and the
shared baseline that comparison depends on. A 2D heatmap of the same grid has
none of those, so 3D has to buy them back.

It earns them for a genuine z = f(x, y) over two ordered, densely-sampled axes
where the shape *between* the samples is the information. It is refused for data
varying in one direction — a line repeated, whose depth is decoration.

### Orthographic, because z is a price

Perspective renders two equal values at different heights depending on where
they sit. On a screen where the vertical axis is a price, that is a chart
misstating its own numbers. Perspective is for photographs; measurement wants
parallel projection.

### A hole is never drawn across

The rule the module exists for, and the third time this repository has landed on
it. A volatility surface with no quote at a strike has a hole; a mesh drawn over
it renders a smooth surface where there is no market — a price a reader could
act on that nobody ever made. Every face touching a missing sample is omitted
and the caption says how many, so the bite out of the surface reads as absent
data rather than as a shape.

`NaN` is refused **separately** from `null`. A missing sample is `null` and says
so; `NaN` is a calculation that went wrong, and letting it read as "no quote"
hides a broken pricer behind a plausible gap.

That is the same rule `trackFromHands` holds for a lost camera frame and
`sceneFrom` holds for containment: **absent is absent, never inferred.**

### A colour ramp that made a trough look like a hole

Measured during review: at the lightness the ramp started at, the darkest faces
sat at **1.65:1** against the panel. A low region would have been
indistinguishable from a gap — contradicting the one claim the module is built
around, in the module that makes it.

The floor is now derived from `NON_TEXT_FLOOR` by a test rather than chosen, so
moving either the ramp or the palette fails loudly. This is the second time a
measured contrast check has overturned a number that looked fine: the first was
`slate-500` reading 3.67:1 where memory said 4.21.

### A fourth test that could not fail

A render test queried `document` and found the **previous** test's SVG, so the
"refuses to draw" case passed while looking at a drawn surface. Scoped to each
render's own container now.

Four phases, four of these, and the shape is the same every time: **an assertion
that something other than the code under test can also satisfy.** I3's pointer
tests fired an event first; I4's concurrency test never reached the race; I5's
consent test was satisfied by the next branch; I6's queried a shared DOM. None
was found by reading.

---

## D5 — The AI Hub is the Super Admin's alone

**Decided by the user on 2026-10-18 and approved as the first milestone.**

Before this decision, `/ai` required only a logged-in session, and the presence
overlay mounted and polled the AI endpoints for every authenticated user. The
Hub reads `/api/ai-core/capabilities/app` and `/api/ai-core/telemetry`, which
were admin-readable. The audit (`docs/audit/MASTER_REPOSITORY_TRUTH_AUDIT_COMPLETE_2026-10-18.md`)
treats this as a boundary defect, not a presentation choice.

**What changed.**

- Server: `api/ai_core.py` `_hub_operator` requires the exact role `superadmin`,
  and is applied to `/capabilities/app` and `/telemetry`. Admin and trader get
  403. The rank dependency alone is not used, because `require_role` is rank-based
  and an admin outranks the trader.
- UI: `/ai` is `superAdminOnly`. The presence overlay mounts only for
  `isSuperAdmin(hubUser.role)`, and its effects are gated, so a summon cannot
  speak for another role. The AI Core Presence tab and its default are gated the
  same way. The AI Hub hub item is `superAdminOnly` in `navConfig.ts` and
  `Sidebar.tsx`.
- Navigation: `/ai-core` moves to `operations`; the seven trader AI pages move to
  `analytics`; `/ai-assistant` becomes top-level, because it is a trader surface.
- Copy: the trader-facing assistant no longer says "AI Hub"; the assistant's
  system prompt in `brain/llm_agent.py` no longer presents itself as the Hub and
  tells the model never to direct a user to it. The prompt wording changed, so
  the assistant's phrasing may shift. That is intended.

**What was decided against.**

- *Two-factor on the Hub endpoints.* Not applied. The owner chose, on 2026-10-18,
  that 2FA (D5) covers the existing Super Admin routes, and that the AI Hub
  endpoints stay on their own role gate. This is a recorded choice, not an
  omission. The Hub's endpoints are tested in `tests/unit/test_ai_hub_is_superadmin_only.py`.
- *Hiding the route's existence from others.* `SuperAdminGuard` still shows
  "SUPERADMIN ONLY / Access denied", which discloses that the page exists. Audit
  §4.4 asks for less disclosure. That is a separate change and stays open.
- *Redesigning the Hub for traders.* Not in scope. Any trader-facing AI page
  needs `flow-prototype` approval first.

**Verified by.** `tests/unit/test_ai_hub_is_superadmin_only.py` and
`frontend/src/test/ai_hub_is_superadmin_only.test.tsx`, both registered in
`docs/GATE_EVIDENCE.toml`. Each guard was reverted in a scratch copy and the
tests were confirmed to fail.

## Owner decisions, 2026-10-18

- **Decision 1, approval-store design: approved as built.** The policy engine takes an explicitly injected durable store and fails closed when none is supplied. There is no silent default.
- **Decision 3, revocation with Redis down: fail closed for every role.** A revoked token is never accepted during a Redis outage. Users are signed out during the outage. This is the chosen policy, not an open question.
- **Decision 4, AIChart size ratchet: map the literal sizes to spacing tokens.** The 22-entry baseline stays. The gate must pass on the token change, not by raising the baseline.
- **Decision 5, Super Admin 2FA: owner is enrolled. Scope is the existing Super Admin routes (`api/superadmin/*`, about 170 routes that share `_require_superadmin`); the AI Hub endpoints are excluded.** Status: enforced. `_require_superadmin` in `api/superadmin/_shared.py` is now `require_superadmin_2fa`, which requires the role and the `two_factor_verified` claim. The claim survives token refresh: migration `e2f3a4b5c6d7` adds `user_sessions.two_factor_verified`, login stores it, and refresh copies it forward. Before that migration, refresh silently dropped the claim, so enforcement would have locked the owner out after the first refresh. Sessions created before the migration default to unverified and must log in with TOTP again.

## Owner decisions, 2026-10-19

- **AI Hub scope: the Hub only, as D5 records.** The Super Admin-only rule covers the AI Hub: `/ai` (the Hub page), the presence overlay, and `GET /api/ai-core/capabilities/app` and `GET /api/ai-core/telemetry`. These are refused to every role below Super Admin on the server, and `/ai` is wrapped in `superAdminOnly` in `frontend/src/App.tsx`. `/ai-core`, the AI Operations page and the other AI Core read endpoints remain admin-level operations pages. `test_admin_keeps_the_rest_of_ai_core` in `tests/unit/test_ai_hub_is_superadmin_only.py` pins that. No code changed for this decision. The reading that would have widened it to every AI Core and AI Operations surface was considered and not chosen.
- **ArgoCD image contract: Helm-native digest.** `k8s/argocd-app.yaml` sets `image.repository=hopefx/ai-trading` and `image.digest=sha256:${HOPEFX_RELEASE_DIGEST}`, which is what `helm/hopefx` renders (`repository@digest`, fail-closed on a missing or malformed digest). `release.yml` fills the placeholder with the digest it pushed and verified. `image.tag` is metadata only and no longer selects the image. The earlier shape (`image.tag` set to the digest) would not have rendered.


## D6 — Spatial redesign of the existing Super Admin Hub

**Approved by the user on 2026-10-19; implementation requested on 2026-10-20.**

The user approved the supplied HOPEFX AI Hub art direction and requested an immersive, detailed, interactive experience integrated into the real application. Redesign the existing `/ai` Super Admin Hub in place; do not add `/ai-hub`, replace `/ai-core`, or change the audience/security policy. The implementation is scoped to AIHubScene.tsx (removed 2026-10-23, see `docs/ai/OWNER_DIRECTIVES.md`) and its page-local Three.js renderer, with route-backed accessible controls and the supplied/generated concept artwork. The shared PresenceCore/head remains unchanged; the WebGL layer is lazy-loaded only on `/ai`.

**Preserved boundaries.** D5 still governs: `/ai` and the two Hub GET endpoints require the exact Super Admin role; the Hub GET endpoints are deliberately not TOTP-gated. `/ai-core` remains its separate Admin/Super Admin operations surface. The latest Arena base `9975187` enforces TOTP on the existing `api/superadmin/*` family and carries `two_factor_verified` through refresh; this UI change does not modify authentication, session, API, trading, account, broker or deployment code.

**Reference use.** OrgoAI/BOPS at `62c7f98d8873707cf792ee518e06868d4f622cde` informs abstract workflow behaviors only (workspace grouping, context, global search/summon, visible status, follow/pin and separate inspect/approve/execute states). No BOPS code, assets, screens, branding or copy are reused. The page is navigational/read-only; consequential actions remain in their existing guarded workspaces.

**Scope limitation.** The generated city/citadel artwork is a static image layer. The Three.js layer provides procedural orbital geometry, a distant arch/pillars and a separate stylized chamber; it is not a fully authored navigable 3D city/GLB interior. A deeper physical architecture experience requires a separate visual-asset and scene-authoring decision. See `docs/ai/AI_HUB_SPATIAL_REDESIGN_HANDOVER.md` for implementation details, evidence and remaining work.

## Owner decisions, 2026-10-20

These decisions widen or reverse earlier entries. Where they conflict, this section wins.

- **One surface, Super Admin only (reverses the admin reading of D5 for AI Core).** AI Core and the AI Hub are one surface. Only the Super Admin may read it. `/ai-core` is wrapped in `superAdminOnly`, and the AI Core read endpoints (`api/ai_core.py`, `_VIEWER_ROLE`) require `superadmin`. Admins receive 403. Tests that pinned the admin split are replaced, not deleted: `tests/unit/test_ai_hub_is_superadmin_only.py`, `tests/unit/test_ai_core_surface.py`, `tests/unit/test_ai_core_defensive_intelligence.py`, and `frontend/src/test/ai_hub_is_superadmin_only.test.tsx`. D5's list of Super Admin only routes is superseded by this entry for AI Core.
- **`/ai` redirects to `/ai-core` (supersedes D6's separate `/ai` page).** The AI Hub no longer renders its own page at `/ai`. The URL is kept as a redirect so old links land on AI Core.
- **Presence and headroom (supersedes D2).** The AI Hub's live presence replaces the AI Core headroom card. **Done 2026-10-20, see "Implementation, 2026-10-20" below.** Originally: the headroom card still renders on AI Core's Overview. It is replaced only when the live full-body presence exists, so AI Core is never left without a presence.
- **Live, not a picture (done in commit prep, 2026-10-20).** The static concept image is no longer rendered behind the Hub. It is removed from the working tree, from the `AIHubScene.tsx` render and CSS, and from the PWA precache file set. It stays in git history and can be restored if the owner asks. The Three.js layer and the overlay remain. The live full-body 3D presence and a moving background are **not done yet**; React Three Fiber is approved but not installed.
- **Hub colours are theme tokens (done in commit prep, 2026-10-20).** `AIHubScene.css` has no hex literals. Each hex was mapped by role to `index.css` tokens: saturated cyan to `--accent`, other saturated hues to `--link`, and neutrals by lightness to `--text-strong`, `--text`, `--text-dim`, `--text-muted`, `--border` or `--surface`. `AIHubThreeScene.tsx` reads the same tokens at load time through the `P` palette, with `white` as the no-DOM fallback. This is a visible colour change: the Hub accent moves from cyan to gold. The `rgba()` literals in the Hub CSS are not counted by the ratchet and are still present; they are disclosed here, not hidden.
- **Redirects.** Presence and landmarks open in-Hub panels, not the AI Assistant. Done 2026-10-20: the central Presence now calls `openContext`, as the landmarks already did. Explicit "open" actions inside a panel still navigate, which is a deliberate user choice.

## Implementation, 2026-10-20 (live presence, Bops and REA)

**Live full-body presence.** `frontend/src/hub/LivePresence3D.tsx` draws a jointed, full-body figure with React Three Fiber 9.8.2 (exact pin, React 19 peer range `>=19 <19.4`). It takes its state from `derivePresence` (unchanged) and its joint angles from `frontend/src/hub/presencePose.ts`, a pure function with tests in `hub_presence_pose.test.ts`. Offline holds still and dark. Reduced motion holds the gesture pose and stops the render loop. The figure sits in the presence plane, lazy-loaded, and has a real button beside it that carries the presence's reason for keyboard and screen-reader users.

**Live background.** `AIHubThreeScene` is mounted behind the presence plane. The plane is an isolated stacking context, and the backdrop sits at `z-index: -1`. Both lazy components load only where WebGL exists. Without WebGL the 2D core draws alone and no three.js is fetched.

**Headroom.** The "Your headroom" card is removed from AI Core's Spend tab. The presence now shows the risk headroom it was missing: until 2026-10-20 `PresencePanel` passed `riskHeadroom: null` on every render, so the presence always read "Not measured". The value now comes from `hub/usePresenceRisk.ts`, which uses the same measured constraints as the risk bar (`lib/risk_headroom.ts`, `remainingFraction`: what is left of the nearest rule). It is `null`, shown as "Not measured", when no constraint can be measured, including below the professional plan. It is never shown as full. Tests: `frontend/src/test/presence_risk_headroom.test.tsx`. **Known gap:** the operator's AI budget (`headroom_usd`) still has no reading on the presence, and the presence does not show budget exhaustion. Refused calls are still enforced by the server.

**Bops, adopted.** Bops' approval rule (reading runs at once; sending, creating and paying wait for an OK) is implemented in `frontend/src/hub/actionPolicy.ts` on the server's own tiers (`view`, `propose`, `approve`, `execute`). Unknown tiers are refused. The client only chooses how to present an action. The server remains the authority for role, 2FA and quorum. **Not yet wired** to any presence action, because the presence does not dispatch actions yet.

**REA, not yet adopted in code.** REA's pattern for this surface is that every claim shows its evidence (source, route, timestamp). The presence's `reason` is a sentence, but it does not yet link to its source. This is open.

**Not done.** Navigating the Hub's capabilities from the presence; showing gated AIs with reasons; the approval dialog for gated actions (`gateFor` is implemented; no dialog yet); lip sync and pointing on the 3D figure (the 2D core still has them); a test that renders the real WebGL canvas (jsdom has no WebGL, so the drawing is checked in a browser only). Browser verification of the 3D figure is still to be done.

## Owner direction, 2026-10-20 (after the remote spatial hub)

The owner's answers, recorded on merge of the remote branch (`dd8c5e2`) with this work:

- **Rebuild on top of the remote; keep its history.** The spatial hub commits (`9d2edcb`, `dd8c5e2`) stay. Their static concept image is no longer the art layer.
- **The AI Hub page is retired.** `/ai` redirects to `/ai-core`. Everything the Hub could do (its destinations, landmarks, workflow routes, command search and inspectors) now lives in AI Core as the **Destinations** tab, next to the **Presence** tab. Nothing is left behind.
- **Live, not a picture.** the concept WebP in the public folder is deleted and the `aihub-concept-art` image and its CSS are removed. The live Three.js scene and the jointed 3D presence replace them.
- **AI Core is Super Admin only, including its read endpoints.** An Admin is refused `/api/ai-core/summary`, `/capabilities` and `/chain` (`test_admin_is_refused_the_whole_ai_core`). The earlier admin-visible test, from before this decision, is replaced.
- **Design direction.** Obsidian surfaces, luxury minimalism, cinematic glass, and real 3D depth only where it carries meaning. Major UI work follows the flow-prototype process before production.

**Known gap, stated plainly:** the Destinations tab and the Presence tab have not been checked in a browser against a running backend. The Chromium check here reaches public pages only, because the superadmin session needs the API.


## Owner decision, 2026-10-21 — mobile AI Assistant

**Approved by the user on 2026-10-21; implementation requested.** The approved flow is the read-only mobile assistant prototype at `mobile-app/prototypes/ai-assistant-approval.html`: enter from **More → AI Assistant**, use the existing authenticated `POST /api/chat/stream` NDJSON endpoint, retain per-user quota/session/grounding/fallback behavior, and surface actual model/provider and read-only tool provenance when supplied by the server. The mobile client must show streaming, explicit stop and recovery states, offline/provider failure, and expired-auth states; a manual resend is a new request that may consume quota because the earlier request may have reached the server. It must not persist conversation contents locally or invent live values. Server-side context remains governed by the existing account chat-memory policy.

**Permission boundary.** This decision authorizes implementation of the mobile chat UI and its client transport only. Generic chat remains unable to place, amend, close, or cancel trades; existing trading workflows and their gates remain separate. Phone calls are not part of this flow. Inbound calling is a later, separate provider-selection/consent phase; outbound calling remains separately reviewed. This decision authorizes no telephony spend, external service activation, release, or deployment.
