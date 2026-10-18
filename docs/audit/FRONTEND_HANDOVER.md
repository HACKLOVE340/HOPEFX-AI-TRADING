# Frontend handover — the AI presence, density, and what is left

## 2026-10-10 target branch update — model access and consumer evidence

On `feature/unsloth-local-model-import`, AI Core's head now uses the same
authenticated, quota-guarded `/api/chat` route as AI Assistant for general
questions. Local layout commands stay local. Replies identify the answering
model or offline platform reference, and a denied request is explicit. Stop
aborts the browser request, but does not guarantee termination of a provider
call already in progress. The Command Center gains a direct **Ask AI** workspace
using `AIChat` and the measured route badge. Its overview no longer claims
fixed confidence or exposure figures as live measurements; the narrow-width
controls wrap. Some illustration-only workspaces still need verified data paths.

This requested branch has 233 capability rows, all declared `live`. Seven now
name static consumer locators; 226 remain unknown. The full inventory is
`docs/audit/AI_CONSUMER_EVIDENCE_REVIEW_2026-10-10.md`. Source locators do not
prove runtime execution. A real provider call, full frontend build and browser
flow remain unverified in this workspace.

---

## 2026-10-17 mute, stale-completion and shared-playback repairs

**Working branch:** `arena/340fc2bc-hopefx-ai-trading`, based on
`6382d2c0f55b81cf833641857e319ea374052a65`. The current worktree is not yet
committed or pushed.

`PresencePanel` keeps one `ConversationTurn` for the life of the panel. Its
constructor previously received only the initial `muted` value, so a later
Aloud/Muted control change could race a new reply. The panel now updates its
long-lived turn synchronously with the control, and muting immediately cancels
active speech while preserving captions/transcript. Per-utterance generations
prevent late completion callbacks from an older answer from settling a newer
one. `frontend/src/hooks/playbackOwnership.ts` gives one current `useVoice`
owner shared arbitration over Web Speech and hook-owned cloud audio, so an old
hook cannot cancel the active owner's playback or clear its speech-bus frame.
Natural cloud-audio completion now detaches the ended element and releases the
lease; audio-construction exceptions revoke their object URL. These are
client-side lifecycle repairs only; they do not abort provider work.

Changed files:

- `frontend/src/hub/conversation.ts`
- `frontend/src/components/ai/PresencePanel.tsx`
- `frontend/src/test/voice_conversation.test.ts`
- `frontend/src/hooks/playbackOwnership.ts`
- `frontend/src/hooks/useVoice.ts`
- `frontend/src/test/voice_speech_ownership.test.ts`
- `docs/REGISTRY.toml`
- `docs/ai/ACTIVE_PRESENCE_VOICE_HANDOFF.md`
- `docs/audit/FRONTEND_HANDOVER.md`
- `docs/ai/AI_HUB_CAPABILITY_INVENTORY_2026-10-17.md`
- `docs/ai/research/2026-10-17/` (approved source-comparison work in progress)
- `docs/ai/MASTER_OUTSTANDING.md` (corrected a measured 217→216 coverage-debt drift)

Regression coverage and verification:

```bash
cd frontend && npm test -- --run src/test/voice_conversation.test.ts src/test/voice_speech_ownership.test.ts src/test/presence_voice_submission.test.tsx
```

Results on 2026-10-17: a clean `npm ci --no-audit --no-fund` installed **732
packages** and resolved a mixed npm/pnpm `node_modules` layout that had caused
two unrelated dependency-wiring test failures. `npm run security:patches --
--run` passed **787/787**. The final full frontend suite passed **318 files / 4,805
tests**, with **3 files / 27 tests skipped**. Focused lifecycle/ownership/presence
regressions passed **3 files / 29 tests**. `npm run typecheck`, ESLint on changed
files, and `npm run build` passed. The build reports the existing ineffective
dynamic-import warning for `hub/handRuntime.ts` and a large `app-account` chunk;
it generated no tracked build changes. `python scripts/doc_metrics.py --check`
passed with 0 drift after the stale coverage-debt figure was corrected to 216.
`python scripts/gate_evidence.py` passed: 47 gates proven able to fail, 0
unproven. A fresh independent read-only review found no remaining actionable
defects and verified that the four earlier lifecycle findings have targeted
regression coverage. `git diff --check` passed. Browser/device audio proof,
hosted CI, and provider-side cancellation remain unverified.

The dated, source-linked AI Hub inventory is
[`docs/ai/AI_HUB_CAPABILITY_INVENTORY_2026-10-17.md`](../ai/AI_HUB_CAPABILITY_INVENTORY_2026-10-17.md).
Protected root agent-policy files were not amended because they require a
two-human amendment process.

## 2026-10-17 Stage B approved-head prototype

**Standalone review artifact:** [`docs/ai/prototypes/stage-b-gold-head/index.html`](../ai/prototypes/stage-b-gold-head/index.html). Open the file directly in a modern browser; it has no build or runtime dependency. It embeds the original `frontend/src/assets/ai-core/library-gold-head.png` byte-for-byte (1672×941, SHA-256 `fb5a247d003d5b51d87f592d2492494cee7d4558b9297bb6b18f140cdb049eeb`) and a locally playable generated 4.6-second en-US voice fixture (Charon). There is exactly one self-contained HTML deliverable in the prototype directory.

The throwaway review surface provides deterministic idle/listening/processing/unavailable/error fixtures, actual local-sample play/stop/replay, a coarse audio-envelope-linked DOM overlay, a separate user-triggered blink-placement overlay, responsive width/layout previews, a reduced-visual-motion control, a short state map, and local-only approve/revise/reject notes. Listening/processing/error service states are visibly simulated; no mic/camera permissions, network APIs, provider, backend, task, agent, trading, uploads, analytics, or production components are touched. The blink and jaw overlays are experiments only: they do not alter the image pixels and prove neither seam-free blink, facial deformation, nor phoneme/viseme lip-sync. A local review button is not task-chat approval.

Chromium verification: passed with the original image dimensions and pinned hash; fixture state selection; embedded sample playback and live amplitude meter; stop and natural-completion feedback; blink/recovery; reduced motion both user-selected and system-preferred; single-flight play; phone width capped at 430px and no horizontal overflow at 390px; local review/clear; zero console errors and zero external network requests. A first-pass independent subagent review found an overlapping-play / stale completion presentation issue, ambiguous reduced-motion wording, and a width-preview defect; the prototype was updated and those behaviors were rechecked. This is browser automation only, not physical speaker, microphone, device or screen-reader evidence.

Post-push screenshot review caught and removed a stray `<` left before the unavailable mock-state button when the interruption fixture was replaced by the real Stop control. A Chromium smoke test then selected all five remaining fixtures without console errors; the refreshed screenshots use the reference/idle state at 1440px desktop and 390px phone width.

**Prototype approval is still pending. Do not implement the approved-head production UI or import this throwaway file into the application until the owner explicitly approves or requests revisions in the task conversation.** The separate approved research workflow completed on 2026-10-17: its final cited catalogue at [`docs/ai/research/HOPEFX_AI_HUB_REFERENCE_CATALOGUE_2026-10-17.md`](../ai/research/HOPEFX_AI_HUB_REFERENCE_CATALOGUE_2026-10-17.md) contains 75 source reports, 15 deep inspections, and 90 detailed records; the workflow reports zero source/deep failures. It distinguishes source documentation from runtime proof and does not claim product completion.

---

**Written 2026-09-15. Branch `claude/add-new-skills-lys862`.**

If you are picking this up, read this file, then run the commands in
[Measure first](#measure-first). Every number below is a snapshot; every number
those commands print is today's. Where they disagree, the command is right and
this document is stale — fix the document, per the standing rule in `CLAUDE.md`.

This is the **frontend / AI-presence** thread. It is not the whole programme.
For the rest see `docs/audit/CORRECTION_REGISTER.md` (97 findings, probed from
the code), `docs/ai/MASTER_OUTSTANDING.md` (owner decisions) and
`docs/audit/LANDING_PLAN.md` (how this branch reaches `main`).

---

## Measure first

```bash
python scripts/correction_register.py --check       # what is open, probed from the code
python scripts/frontend_page_shell_ratchet.py --check
python scripts/frontend_colour_ratchet.py --check
python scripts/frontend_emoji_ratchet.py --check
python scripts/frontend_size_codemod.py --check     # what density still cannot reach
cd frontend && npx tsc --noEmit && npm run lint && npx vitest run
```

Measured 2026-09-15, immediately before this document was written:

| Measure | Value |
|---|---|
| Correction register | 97 findings · OPEN 1 · PARTIAL 9 · OWNER 8 · FIXED 79 |
| Pages on the standard shell | 61 of 62 — **1 off**, `/terminal`, deliberately |
| Colour literals | 3,552 across 190 files |
| Emoji used as icons | 750 across 125 files |
| Inline `fontSize` the cascade cannot reach | 2,108 (was 2,871) |
| Numeric spacing utilities | 1,089 |
| Frontend tests | 180 files · 3,053 tests · all pass |
| eslint | 0 errors · **17** warnings — all one a11y rule, all triaged 2026-09-15 as that rule's blind spot (it never looks UP at a wrapping `<label>`). The eighteenth was real: `superadmin/ui.tsx`'s `Toggle` gave 64 switches no accessible name. Do not clear the 17 with an `aria-label` |

---

## What was built, and why it is shaped that way

Four commits on this branch, newest last.

### `e9f00a0a` — the presence gets a head, eleven faces, and a voice

**The head on every page was mute.** `PresenceAnywhere` rendered
`<PresenceCore presence={…} size={…} />` and passed no `utterance`, no
`speechProgress`, no `speaking`. So `mouthFor` ran with `speaking=false` on
every frame of every page and returned `{ openness: 0 }` — the mouth was painted
shut while the platform talked. Nothing was broken in `head.ts`; speech was
component state inside `useVoice`, and a head elsewhere in the tree had no way
to learn synthesis had started. That is the dead-control shape.

`hub/speechBus.ts` is the fix: a module store `useVoice` publishes to and
`useSpeech()` subscribes to. It normalises at the boundary — silence clears the
utterance and the progress together, a non-finite progress becomes null, speech
with no text is silence. **Null progress stays null all the way through**:
`mouthFor` reads null as "speaking, unmeasured" and holds a steady shape,
whereas zero would pin every head in the app to the first character of the
utterance.

**The head was an outline, and an outline has no orientation.**
`head.ts::headMesh` now builds a volumetric wireframe skull that yaws, pitches
and rolls, and hinges its mandible on the character being spoken.

**The head had one face.** `hub/headModes.ts` holds eleven — panicking,
refusing, worried, concerned, speaking, listening, mimicking, detection,
reaction, awareness, dormant — and **there is no `setMode`**. `chooseHeadMode`
reads the same measurements the presence machine reads and returns the mode
those signals justify, plus the sentence naming which measurement chose it and a
0..1 severity. A settable mood is a decorative live value with a face, which §22
already forbids in ring form.

Two of the modes are refusals, and they are the interesting ones:

* **`mimicking`** requires a live vision source, not a camera permission.
  Mirroring a face nobody measured is a fabricated claim about the operator.
* **`panicking`** requires a catastrophic measurement rather than a loud one. If
  an amber alert could reach it, it would be reached constantly, and an operator
  learns to ignore a face that is always alarmed.

`refusing` is a mode this codebase needed and did not have: `ai/ledger/decisions.py`
records refusals as first-class entries rather than failures, and the presence
had no way to show one, so a refusal looked like an error — which invites a retry.

`expressionFor` separates **meaning** from **motion**. Brow, eyelids, tilt and
pupil are the reading and reduced motion keeps every one of them; tremor,
breath, sweep and the scan are motion and reduced motion removes all of them.
Hiding a raised brow from the operator who asked for a still interface would be
an accessibility setting that removes information.

### `0d9a958e` — the head becomes a lit hologram with a face

Owner reference: a cyan holographic head, front-lit, with a recognisable face
and a neck. Three things were missing.

* **No face.** Every point sat at the profile radius, so straight on it was an
  egg with features painted on it. `faceRelief(u, v)` is the displacement —
  nose, brow ridge, sockets, cheeks, lips, philtrum, chin, temples — each a
  product of two Gaussians so it stays continuous, all multiplied by a window
  that reaches zero behind the ears.
* **No neck.** Its own geometry, outside the shell, so the jaw cannot drag it
  and the relief cannot reach it: a neck with cheekbones is not a neck.
* **No surface.** Contours cannot make a head solid — you see the back of the
  skull through the front however dense the wire gets, because nothing is
  filled. `headSurface` samples the same geometry as quads carrying a Lambert
  term, a Fresnel rim and a Blinn-Phong highlight.

**Why arithmetic and not a loaded mesh.** A `.glb` is bytes nobody can review in
a diff, needs a loader and a renderer this canvas does not have, and the head
must respond to measurements anyway — a jaw hinging on the character being
spoken, brows carrying a risk reading — which means driving vertices at runtime
either way. **If you are tempted to add three.js, read the "Not worth doing"
section below first.**

Four things were found by rendering rather than by reasoning, and each changed
the geometry: the first shaded render was a flat slab (relief too shallow to
tilt a normal); the second a teardrop (the profile closed to zero at both
poles); the third blocked into hard squares (canvas fills a quad with ONE
colour, so a tight specular exponent is aliasing, not a highlight); and the scan
band was twice wide enough to sit across the eyes like a blindfold.

**It was far too slow, and the first two fixes were wrong.** ~900 visible quads
× (one fill + one seam-stroke) = 108,000 draw calls per head per second. The
eleven-mode review page measured **3.1 FPS**. Removing the bloom and memoising
the geometry took it to 4.1 — because the geometry was never the cost. The
surface is now painted once per **pose** into an offscreen canvas and blitted
with a single `drawImage`. One 460px head: **44.8 FPS, 1 drawImage, 131 fills
per frame.**

Two things that cache had to get right, both learned the hard way:

* The memo key is **quantised**, because the pose is driven by a breath and a
  blink that jitter by fractions no pixel can show. Without rounding it would
  never hit while the head was merely alive.
* The cache is **per component**, not per module. With more than one head on
  screen a shared cache is worse than none, since each pose evicts the last —
  measured, a module-level cache left the review page exactly where it was.

**A test caught a real regression here.** Re-proportioning the head to the
reference (1.44 radii tall, was 1.3) broke `drops the chin as the mouth opens`:
a pure hinge moves a chin that far below the pivot mostly *backward*, and the
perspective divide shrank the retreating chin by more than the swing lowered it,
so `mouthOpenness` 1 drew a chin marginally **higher** than 0. The mandible now
translates as well as rotates, which is what a real one does past a small angle.
That assertion is exactly the one that would otherwise have been quietly relaxed.

### `c2811c06` — density becomes the person's choice, and is found to be dead

`lib/densityPref.ts` stores the choice; Settings → Appearance carries the
control. `densityFor(pathname, pref)` lets it override the route table in both
directions, with **one floor it cannot cross**: a data surface never loosens
below `ultra`, because how many rows of open risk fit on screen is not a taste
question.

Then the finding. Making a control settable is not the same as making it
effective, and shipping the first without checking the second would have been a
second dead control stacked on the first. **DENSITY-CANNOT-REACH (P2):**
`data-density` is stamped on every route and specified across three tiers, and
it reached **29** class usages against 2,871 inline `fontSize: <number>` and
1,089 numeric spacing utilities. A literal pixel is not in the cascade. *That is
why the interface did not feel dense at any setting — there was no density to
feel.*

What is alive was proven in a browser, not asserted: comfortable / promax /
ultra resolve to gap 16 / 10 / 7px, body 15 / 13 / 12px, card padding
20 / 14 / 10px.

**A test had to be rewritten.** The first version used jsdom's
`getComputedStyle`. The tiers live inside `@layer base`, which jsdom's CSSOM
drops entirely, so it returned empty strings — it would have passed against a
*broken* cascade, which is how a control stays dead. It now parses `index.css`
and asserts the tiers are monotonic and separated by a real margin rather than a
rounding one.

### `b86d8478` — 763 inline font sizes reach the token layer

`scripts/frontend_size_codemod.py`, built on `frontend_token_codemod.py`'s
proven rules and **importing** its span-finding and canvas exclusion rather than
copying them — two implementations of that hazard would drift, the second one
silently, in a chart nobody opened.

Every substitution is byte-identical at the default density, verified in
Chromium: all seven tokens match the literal they replaced at `promax`, and now
move at the other two tiers. 2,871 → 2,108.

Sizes **between** tokens are reported and never rewritten — 12px (×638), 11px
(×532), 10px (×255), 14px (×217) each need a decision per call site. Spacing is
out of scope for a stronger reason: `padding: 14` is byte-identical to
`--pad-card`, and 14px of padding might be a card, a row, a modal or a button.

**An injection survived all nineteen tests**, and the lesson generalises. The
test written for the pattern's anchor — `fontSize: 130` must not become
`var(--fs-body)0` — is protected by the **table**, not the pattern. The case the
anchor really guards is `fontSize: 13 + offset`, which an unanchored version
rewrites to `'var(--fs-body)' + offset`: a string concatenation that
type-checks, renders `var(--fs-body)4`, and is silent. If you write a codemod
here, injection-test it; the obvious reading of your own regex will be wrong.

**A gate fired and was not bypassed.** `check_secrets.sh` flagged eleven lines —
`smtp_password: ''`, `has_api_key: boolean`, `const ForgotPassword: React.FC`.
It matches credential *key names*, right for YAML and wrong for source; `.py`,
`.js`, `.ts` and `.sh` were already excluded for that reason and `.jsx`/`.tsx`
were missed, because `\.ts$` is anchored and does not match `.tsx`. The gap
survived because the hook is `types: [yaml], pass_filenames: false`, so it only
runs when a YAML file is staged. The exclusion is now consistent, and the
compensating control was **verified by injection**: a real AWS key planted in a
new `.tsx` was caught by `detect-secrets` at line 1.

---

## What is left, in the order I would do it

The plan is `docs/audit/plans/2026-09-15-frontend-ultra.md`; Tasks 1–2 are done,
Tasks 3–11 are not. This section is the *current* reading of them, which
supersedes the plan where they differ.

### 1. Finish what the codemod started — close DENSITY-CANNOT-REACH

**Why first:** everything the owner asked for about density is blocked behind
it, and the mechanism is already built and proven.

2,108 inline sizes remain. They are not all substitutable, and the work divides:

| Bucket | Count | What to do |
|---|---:|---|
| `fontSize: 12` | 638 | A decision, not a substitution. 12 sits between `--fs-label` (11.5) and `--fs-body` (13). Sample the call sites: if most are table cells, they are body text at the wrong size and should become `--fs-body`, which moves them 1px at the default. **That needs the owner's word**, because it changes what pages look like today. |
| `fontSize: 11` | 532 | Same question against `--fs-label` (11.5). |
| `fontSize: 10` / `9` | 350 | Probably `--fs-micro` (10.5). Same question. |
| `fontSize: 14`/`16`/`18`/`20`/`22`/`24` | 461 | Between `--fs-value` and `--fs-head`. The type scale may be missing a step; consider adding one rather than rounding 461 sites. |
| Numeric spacing (`p-4`, `gap-3`, …) | 1,089 | Needs a spacing scale decision first. `--pad-card` / `--pad-row` / `--gap-grid` exist; a fourth for buttons and a fifth for modals probably should. |

**Do not** rewrite a bucket to the nearest token without asking. The codemod's
whole safety argument is that nothing moves at the default density, and rounding
638 sites by 1px abandons it.

A **size ratchet** now exists and blocks — `scripts/frontend_size_ratchet.py`,
wired into `pre-commit` on 2026-09-15, baselined at **3,198 unreachable sizes
across 194 files**. Same rule as the colour and page-shell ratchets: a rise
blocks, a new file carrying any literal size blocks, and a file that reaches
zero must have its line DELETED from `docs/FRONTEND_SIZE_DEBT.json` rather than
left at 0.

It does not decide anything — the bucket decisions above are still the owner's.
It stops 3,198 becoming 3,500 while they are made, which is what the colour
ratchet did for the codemod on that side and the reason that codemod's 1,777
retired literals stayed retired.

`scripts/correction_register.py`'s `DENSITY-CANNOT-REACH` probe now imports
`count_split()` from the ratchet instead of keeping its own three regexes, so
the figure the register prints and the figure the gate holds cannot disagree.
Two counters of one population drift at the first edit — that is how
`frontend_page_shell_ratchet` came to print "37 of 72" against a real
population of 63.

One injection against it **survived** the first eleven tests and is worth
knowing about: removing the `if not baseline` guard left everything green,
because with a populated tree every file then failed as "no baseline entry" and
the check still returned 1. The guard's real job is the case those tests never
reached — nothing scanned AND nothing recorded, where a moved or renamed
`frontend/src` falls straight through to `return 0` and reads exactly like a
clean tree. The twelfth test covers it.

### 2. The pages off the standard shell — one left, deliberately

This section was written when there were five. `python
scripts/frontend_page_shell_ratchet.py --check` is the current figure and
names what is left; as of 2026-09-15 that is `Trading` alone, by the owner's
decision. The five it named were:

```
AICore · DocsPage · SuperAdminDashboard · Trading · TradingDashboard
```

Nine were migrated on 2026-09-15. `NotificationsPage` and `Settings` had a
single `page-content` root each. `WalkForward`, `Profile`, `StatusPage` and
`Affiliate` were multi-root and took one shared shell. `CryptoCheckout` was
multi-root and took **five** — see below. `NuclearDashboardPage` needed the
fourth width, and `MLDashboard` was ordinary.

**The pattern for a multi-root page — let the shell OUTLIVE the branch.** These
pages return early for loading, error and signed-out states, and each return
carried its own bare root, so those states rendered a sentence with no heading
and no way onward — at the moment an operator most needs both. Do NOT wrap each
branch in its own shell: declare the page's identity once as a `shell` object,
spread it into every branch, and let the branch decide only the body.
`frontend/src/test/the_shell_outlives_the_branch.test.tsx` holds it across four
pages and was red on eleven of twelve assertions before the work.

**Not every multi-root page wants ONE shell.** `CryptoCheckout`'s five roots are
five steps of a wizard — Crypto Checkout, Send Payment, Confirming Payment,
Payment Confirmed — and each legitimately has its own title. A page whose
branches are STATES of one screen wants one shell; a page whose branches are
SCREENS wants one each. Read the branches before assuming.

**`PageShell` now has a fourth width, `full`, and a `fills` prop.** Four pages
could not migrate because every width was a `max-w-[…]` constraint and they are
workspaces — a chart surface, an order book, a plane. Forcing one into a
max-width letterboxes it and takes away screen the operator was using, which is
a migration that REMOVES what a page displays. `fills` gives the body
`flex-1 min-h-0` so an inner scroller can scroll; it is a separate prop from
`width="full"` on purpose, because a full-bleed page that scrolls as one long
document is also a real shape. Held by
`frontend/src/test/the_shell_has_a_full_bleed_width.test.tsx`, including an
assertion that the three existing widths are untouched.

**Watch for a page that renders its own `<RelatedPages>`.** `PageShell`'s footer
is on by default, so leaving one in the body puts TWO "Where to next" blocks on
the page. `MLDashboard` did; its links moved to the shell's `related` prop,
which puts hand-picked links ahead of the derived ones. All nine migrated pages
were audited for this.

**Settled 2026-09-15. Two of the three are migrated; the third is off on the
owner's instruction.**

Every remaining page had a **designed header** that `PageHeader` could not
express. It is a bordered title bar with `title`, `subtitle`, `breadcrumbs`,
`badge`, `actions`, `tabs` and `icon` — no tone, no hero, no slot for a page to
supply its own.

| Page | Its header | What flattening it would have cost |
|---|---|---|
| `DocsPage` | A hero band: brand-styled h1 with "FX" accent-coloured, subtitle, live status badge, the documentation search box, 48px above the fold | The brand treatment, and the page's primary control |
| `SuperAdminDashboard` | A danger card: red top border, gradient icon tile, `MASTER CONTROL` badge, the operator's name, the live engine-health pill | The red is **functional** on the page that holds the kill switch, not decoration |
| `Trading` (`/terminal`) | A terminal `TopBar`: symbol picker, timeframe, live tick, WS status, emergency stop | Vertical space on the order-entry screen, and the header band pushes the live tick down |

So none of the three was "not done yet". Each was a page where the migration as
it stood would have **removed what the page displays**.

**The owner chose option 2 — give the shared header the capability.** What
shipped:

* **`hero?: React.ReactNode` on `PageShell`.** It renders in place of the
  standard header; the page still gets the width, the section rhythm and the
  derived "Where to next" footer. `title` became **optional** in the same
  change, because a prop the shell ignores on the hero path is exactly the
  dead-control shape this repository keeps finding. Exactly one of the two is
  the contract, and the shell `console.warn`s in development when a caller
  gives both (the hero wins) or neither.
* **`tone` on `PageHeader` was deliberately NOT built.** With `hero` carrying
  both designed headers verbatim, nothing would have passed `tone`. Shipping it
  would have been a second dead control in the commit that closed the first.
* `DocsPage` → `width="full"`, hero = its brand band, body = the 900px sections
  column unchanged.
* `SuperAdminDashboard` → `width="wide"`, hero = breadcrumbs + the red danger
  card, body wrapped in one `<div>` so the shell's section gap does not stack
  with the margins that layout already carries. It stops 96px earlier than the
  1536px `.page-content` on screens wider than 1440 — the only visual change,
  and it is the standardisation this shell exists for.

Proven by `frontend/src/test/the_shell_takes_a_designed_header.test.tsx` (9
tests), red before the change and injection-proven three ways afterwards: the
hero never rendered (2 fail), the hero rendered alongside the standard header
(1 fail), and the both-were-given warning suppressed (1 fail).

**`Trading` (`/terminal`) stays off, and that is a decision, not debt.** The
owner was asked directly and answered "Not now — leave /terminal alone". It also
carries a second constraint whatever is chosen: `flow-by-flow`'s risk floor puts
`/terminal` at **R3** — an order-entry surface with an emergency stop — and §5
requires a `flow-prototype` approval surface and explicit owner approval before
a major UI/UX change there. No post-hoc approval. It remains the single entry in
`docs/FRONTEND_PAGE_SHELL_DEBT.json`; do not migrate it without that approval.

**`TradingDashboard` is no longer counted, and that is a fix not an exemption.**
`/observability` rendered `<><Observability /><TradingDashboard /></>` as
siblings. `Observability` is on `PageShell`, so its header, body AND "Where to
next" footer rendered — and then several hundred pixels of engine grid rendered
after it, outside the shell. **The footer sat in the middle of the page.**

It also made `TradingDashboard` unmigratable in the obvious way: giving it its
own shell would have put two h1s and two footers on the route, which is what the
ratchet was asking for. The ratchet was not wrong — `_routed_pages` counts any
component named in a `<Route element=…>`, and that is the right rule; the ROUTE
was wrong. `Observability` now renders the grid inside its own shell, the route
is one component, and the count corrects itself to 62 pages.

**Look for this shape elsewhere.** Any route whose element is a fragment of two
page-level components has the same defect waiting. Grep `App.tsx` for
`element={wrap(` followed by `<>`.

### 3. ~~Pages that render but fetch nothing~~ — WITHDRAWN, the measurement was wrong

**Do not act on the list this section used to carry.** It named eleven routed
pages as calling no API, and five as "worth wiring": `AIAssistant`,
`NuclearDashboardPage`, `SystemReliability`, `PositionDetail` and
`GeopoliticalRiskPage`.

Re-measured 2026-09-15, **all five were already data-wired** — by three
different mechanisms, none of which a grep of the page file can see:

| Page | How its data actually arrives |
|---|---|
| `AIAssistant` | renders `<AIChat>`, which calls `aiAssistantApi.send`; also reaches `hooks/useVoice.ts` |
| `NuclearDashboardPage` | renders `<NuclearDashboard>`, whose `GeopoliticalPanel` uses `useQuery` |
| `SystemReliability` | lazy-loads `superadmin/SystemReliabilitySection`, which calls the API directly |
| `GeopoliticalRiskPage` | calls `useQuery(fetchWorldMonitorViews)` in its own file |
| `PositionDetail` | reads `useStore(selectPositions)` — the global store, hydrated by whoever fetched the positions |

The old list came from looking for a fetch **in the page file**. A page that
delegates to a child, or reads a store someone else filled, is indistinguishable
from a page with nothing behind it. The section had already hand-exempted
`Settings` and `Hub` as "shells whose children fetch" — that exemption was the
tell that the predicate was wrong, not that those two were special.

Acting on it would have been **worse than ignoring it**: adding a second fetch
to a page whose child already fetches duplicates a request and can put two
sources of truth on one screen.

**The replacement measures the import graph**, which is what "does this page
show live data" means:

```bash
python scripts/frontend_data_reachability.py          # the report
python scripts/frontend_data_reachability.py --json   # machine-readable
```

Measured 2026-09-15: **70 of 73 routed pages reach live data** — 67 in their own
file, 3 through a child or the store. The three with nothing behind them are
`DocsPage`, `PrivacyPolicy` and `TermsAndRiskDisclosure`, and all three are
correctly static: they are documents.

It does **not** block and is not a ratchet, deliberately. A static page is a
legitimate page, and a gate that pushed a privacy policy to fetch something
would be making the product worse to move a number.

Two wrong answers the script itself gave before it was trusted, both now pinned
as tests in `tests/unit/test_frontend_data_reachability.py`:

* it reported `TwoFactorSetup` — the page that enrols a second factor, with five
  `api.get<T>(...)` calls — as having no data, because a TypeScript generic sits
  between the method name and the parenthesis;
* it reported `DocsPage`, whose only state is a search box, as reaching live
  data, because every page reaches `hooks/useApi.ts` through `PageShell`.
  Importing the module that *defines* `tradingApi` is not calling it.

Comments and string bodies are stripped before the markers are matched — F255,
the fifth time a checker in this repository has been caught reading prose as
code. All five stripping and walking behaviours are injection-proven.

### 4. The three surfaces the owner asked for and nobody has built

From the owner's 2026-09-14 brief, still entirely unbuilt:

* **An AI room on `/ai-assistant`** — a panel showing the AIs that are actually
  active, discussing the market. The refusal rule matters more than the panel:
  it must show only real activity, and say "standing by" when there is none.
  Inventing a conversation is the exact defect this codebase keeps finding.
* **A community with AI participants** discussing sentiment and news, linked to
  that room. **`api/community_chat.py` already exists and is already consumed**
  — `pages/ChatPage.tsx` (296 lines, routed at `/chat`) uses `chatApi` and
  `openAuthenticatedWebSocket`. *An earlier note in this session claimed it had
  zero frontend consumers; that was wrong, and re-measuring is what corrected
  it.* So this is an extension of a live feature, not a greenfield build: AI
  participants need a **badge** so a human always knows who is a model.
* **Live news inside the community**, where an AI can tag an item and humans can
  reply in real time. Attribution is the hard part: which model tagged it, and
  on what evidence.

### 5. Motion, elevation, and the round-edge transparency the owner asked for

Plan Tasks 3 and 4. **The motion half of this entry was wrong and is corrected;
the elevation and transparency half is real and is blocked on approval.**

It used to read: "There is no motion layer: transitions are per-component
inline strings, so there is no way to honour `prefers-reduced-motion` in one
place." Measured 2026-09-15, `prefers-reduced-motion` **is** honoured in one
place, and has been. `index.css` carries an unlayered, `!important` universal
rule:

```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.001ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.001ms !important;
    scroll-behavior: auto !important;
  }
  .hover-lift:hover { transform: none; }
}
```

Being unlayered and `!important` is what makes it work: it outranks Tailwind's
`@layer` rules *and* a component's own inline `style` attribute, so it reaches
all 152 inline `transition:` strings and all 192 Tailwind `transition-*` /
`animate-*` classes. A second block zeroes `--dur-fast` / `--dur-base` /
`--dur-slow` for the call sites written as `var(--dur-*)`.

The canvas half — which no stylesheet can reach, because a canvas is not the
cascade — is `hub/usePrefersReducedMotion.ts`, already asserted by
`hub_viz.test.tsx` and `hub_spatial.test.ts`. Outside `src/hub/`, 17 files call
`requestAnimationFrame`; every one was opened, and every one is a resize or
visible-range handler being rAF-throttled, not an animation loop.

**What was genuinely missing was the test.** A WCAG 2.3.3 guarantee for most of
the app rested on one CSS block that nothing pinned: it could have been deleted,
stripped of an `!important`, or moved inside `@layer` with the whole suite
staying green. `src/test/motion_can_be_switched_off.test.ts` now pins it — 9
tests, injection-proven five ways (block removed · `!important` dropped · moved
into `@layer` · the hover-lift transform reset removed · the pseudo-element
selectors dropped).

`hub/a11yMotion.ts` remains the right home for a *token* motion layer — named
durations and easings a component asks for by name — but that is a refactor of
152 call sites, not a missing a11y control, and it should be priced as one.

**Still open, and NOT to be started without approval:** elevation and the
owner's "some of the round edge to be transparent". That is a visual redesign
across the shared surfaces, which `flow-by-flow` §5 puts behind a
`flow-prototype` approval surface and explicit owner sign-off. No post-hoc
approval. Build the prototype, show it, then implement.

---

## Not worth doing, and why — read before you "improve" these

**Do not replace the procedural head with three.js and a rigged model.** It
costs ~600KB plus model bytes and a WebGL renderer on the page that places
orders, and it does not remove any work: the head must still hinge its jaw on
the character being spoken and move its brows on risk headroom, which means
authoring morph targets and driving them at runtime. The current head is not
photoreal and will not become photoreal in canvas 2D — that limit is real and
was stated to the owner. If the owner later decides photoreal is worth the
dependency, scope it properly first; do not start it as a refactor.

**Do not make the head bloom with `shadowBlur`.** It is the most expensive
operation in the 2D context. At ~150 blurred fills per head per frame it took
the review page to 3.1 FPS. The rim is brightened by colour instead, which costs
nothing and is a difference nobody could point at.

**Do not add a second copy of the codemod's canvas exclusion.** Import it.

**Do not relax `drops the chin as the mouth opens`, or any assertion that goes
red under a re-proportioning.** It caught a real inversion. Three tests in this
session were found to be proving nothing and were rewritten rather than trusted.

**Do not raise a ratchet baseline to get past it.** Both frontend ratchets are
currently at their measured value with no slack.

---

## Traps this session actually fell into

Recorded because each cost real time and each is easy to repeat.

1. **A test that passes against the broken code proves nothing.** Three tests
   were rewritten for this in one session. Injection-test anything that guards
   a rule.
2. **jsdom is not a browser.** It has no canvas, and its CSSOM drops `@layer`
   entirely. Two tests were written against it that could not have failed.
3. **Detaching a DOM node does not stop its `requestAnimationFrame` loop.** A
   "one head" performance measurement was actually twelve heads still drawing,
   and the number was wrong by an order of magnitude.
4. **When a measurement looks alarming, suspect the measurement.** 3.1 FPS was
   real; "one head at 5.2 FPS" was not.
5. **Re-measure a claim before repeating it.** The "community chat has zero
   frontend consumers" note above was wrong and would have sent the next person
   building something that exists.
6. **A checker that reads prose is not reading code — except when it is meant
   to.** `frontend_colour_ratchet.py` counts a hex in a comment *deliberately*
   and documents why ("a literal written in a comment is a literal the next
   contributor copies"). I assumed it was the F255 defect and it was not;
   reading the script settled it in one command.

---

## Where things live

| What | Where |
|---|---|
| The presence, drawn | `frontend/src/hub/PresenceCore.tsx` |
| Its geometry and lighting | `frontend/src/hub/head.ts` |
| Which face it wears, and why | `frontend/src/hub/headModes.ts` |
| What the platform is saying, anywhere | `frontend/src/hub/speechBus.ts` |
| The presence on every page | `frontend/src/hub/PresenceAnywhere.tsx` |
| The AI Core plane | `frontend/src/hub/PresenceStage.tsx` · `components/ai/PresencePanel.tsx` |
| Layouts (focus/compare/split/timeline/war_room/presentation) | `frontend/src/hub/layout.ts` |
| Density tiers and palette | `frontend/src/index.css` · `components/system/PageSurface.tsx` |
| The density preference | `frontend/src/lib/densityPref.ts` |
| The size codemod | `scripts/frontend_size_codemod.py` |
| The colour codemod | `scripts/frontend_token_codemod.py` |
| The plan this came from | `docs/audit/plans/2026-09-15-frontend-ultra.md` |

---

## Checkpoint 2026-10-15 (evening) — theme unified, light-mode sweep begun, elite-standard directive in force

**Read this first if you are picking up mid-flight.** Everything above still
stands; this section is the newest truth.

### Owner directives now in force (verbatim intent, condensed)

- **A (product work, not docs):** every page must work like a production page;
  named pages (Settings, light mode, AI megapage, Backtest all-symbols, Master
  Control, Orders, Super Admin) are EXAMPLES — the standard applies to ALL 106
  routes. Nothing is "FIXED" without live, real-time confirmation in the
  running app. Brutal debugging, frontend AND backend.
- **B (bops-parity blueprint):** the AI hub must grow into the three-repo trust
  model (control plane / bounded job runner / execution kits), one action
  lifecycle (drafted→normalized→policy_checked→approval→executing→…→reconciled),
  a capability registry, and TRUTHFUL status labels (measured / configured /
  available / not available — never imply a feature from an import). First
  vertical slice: the AI Hub job console. Live trading ALWAYS additionally
  passes safety kernel + gate + reconciliation. No general shell, no
  model-written executable code as a default capability.
- **C (elite standard, 2026-10-15 latest):** after every page, ask: is this how
  it should work — a professional, comprehensive, institutional-grade workspace
  with top-tier depth? Research broadly (TradingView, Bloomberg Terminal,
  IBKR, OpenBB, Kraken Pro, Binance, Linear/Datadog-class admin design, 100+
  sources) and combine into one elite surface per page. Light mode must be
  FULLY light — no dark-theme colour may remain when light is on (and vice
  versa: dark surfaces stay coherent in dark). Every page OPERATIONAL — a page
  that merely redirects is not doing its job. Add tasteful motion/animation.
  AI pages must announce themselves as AI; the AI assistant must recognise each
  user and their role. DELETE NOTHING — every existing feature has a purpose;
  redesigns reorganise and preserve.

### What landed this session (all pushed to the Arena branch, remote-verified)

- `1707e3a3` — **Light mode: one theme authority.** The Settings Appearance
  section ran a parallel theme system (own storage key, inline `--bg/--surface/
  --text` root styles outranking the whole `[data-theme="light"]` block, no
  ThemeContext sync, no canvas-cache invalidation). ThemeContext now stores the
  PREFERENCE (dark|light|system) under `hopefx-theme`, resolves 'system' via
  live matchMedia subscription, applies `data-theme` synchronously, and
  invalidates the token cache. AppearanceSection drives it via `setPreference`.
  Backend GET/POST `/api/settings/appearance` verified live (round-trips
  dark→light→system→dark). Regression suite:
  `src/test/appearance_section_one_theme_authority.test.tsx` (6 tests).
- Light-mode literal sweep (same working tree as this checkpoint): the six
  remaining "deliberately dark" surfaces now follow the theme —
  `GenerationWorkbench` panel ground/border/inks, `AIChat` message-bubble
  borders, `AIChart` (warn/loss colours tokenised; chart + data effects now
  take `theme` in deps so canvas repaints on switch; volume bars use
  `resolvePaint('rgb(var(--bull-rgb)/0.3)')`), `TermsAndRiskDisclosure` sticky
  header band, `GlobalAttackMap` (all Leaflet chrome tokenised; the tile filter
  is the only per-theme branch: night-glass in dark, unfiltered in light).
  Their pins were retired in BOTH registers (`audit-2026-10/codemod_dark_
  grounds.py` PINS + `dark_grounds_map.json`, and the PINNED dict in
  `src/test/theme_literals.test.ts`). Colour ratchet: **456→425 literals,
  77→74 files** this session; baseline adopted, `--check` clean.

### Platform census results (harness scripts in /tmp — recreate from this recipe)

- **Routes:** App.tsx = 106 `<Route path>` entries → 78 components; element form
  is `wrap(gated('perm', <Component />))`. Parse with a multi-line regex over
  `<Route\b([^>]*?)/?>`, last capitalised JSX tag = component.
- **Links:** every `to=`/`href=`/`navigate(` target in frontend/src resolves
  against the route table — **0 dead links** (segment-wise match; `:param`
  matches any segment, splat matches all).
- **Endpoints:** 743 endpoint literals across all named API surfaces
  (`api`, `tradingApi`, `mlApi`, `superadminApi`, … in `hooks/useApi.ts`) all
  map to live backend routes in `/openapi.json` — **0 structural 404s**.
  Matching rules that matter: axios baseURL adds `/api`; template literals
  (`${id}`) and string concatenation append path params at runtime (a frontend
  literal may legitimately match a deeper backend path); FastAPI trailing-slash
  routes 307-redirect.

### Environment (sandbox re-provisions between turns — ALWAYS re-verify first)

- Backend: uvicorn `app:app` on 0.0.0.0:8000 (PATH=.venv/bin, PYTHONPATH=repo
  root, APP_ENV=development, RATE_LIMIT_DEFAULT_ENABLED=false, ephemeral
  SECURITY_JWT_SECRET). Redis on 127.0.0.1:6379 with requirepass from `.env`
  (redislite orphan pattern: launcher exits with AuthenticationError but the
  server survives — verify with redis-py + the .env password; do NOT relaunch).
- `.venv` = requirements-ci minus hdwallet, plus hdwallet --no-deps,
  pre-commit, redislite, ib_insync 0.9.86, torch 2.14.1+cu130. Frontend
  node_modules complete; `static/` built by vite (gitignored — rebuild after
  frontend changes: `cd frontend && npm run build`).
- Logins (passwords in `.env`, read programmatically, NEVER print):
  superadmin@hopefx.io (BOOTSTRAP_SUPERADMIN_PASSWORD), admin@hopefx.io,
  trader@hopefx.io. Login: POST `/api/auth/login` `{email,password}` →
  `{access_token}`. Authenticated endpoints 503 fail-closed without Redis.
- yfinance circuits are OPEN by design (no external market hosts in the
  sandbox) — pages must degrade honestly; that degradation is itself auditable.

### The queue (owner-standard, in order)

1. **Live page sweep:** for each of the 78 components — jsdom render-smoke
   (crash/blank detection), live GET of its endpoints with a real token,
   essay-page heuristic (prose where a working control belongs). Fix what fails.
2. **Backtest ALL available symbols** (owner-named; enumerate the backend
   symbol universe, not a hardcoded list).
3. **Orders, Master Control, Super Admin** — operate each control live; no
   dead clicks, no wrong redirects.
4. **AI megapage split** — the AI route crams 6–9 pages into one; split into
   proper surfaces WITHOUT deleting any capability (owner: everything serves a
   purpose). AI pages must self-identify as AI; assistant greets the user by
   name and role (identity is in the token/user record — wire it).
5. **Elite redesign pass** per directive C, page family by page family, with
   the research corpus (see docs/audit/ELITE_WORKSPACE_STANDARDS.md when it
   exists — being built from the TradingView/Bloomberg/OpenBB/IBKR study).
6. **Motion pass:** tasteful animation on state transitions, page enters,
   alert pulses — never on repeated-action tools (TradingView lesson: muscle
   memory beats visual tidiness in hot paths).
7. **AI-hub bops-parity Phase 0 + job-console slice** per directive B.

### Verification protocol (non-negotiable)

Reproduce → fix → test → **confirm live** (real HTTP against :8000, real jsdom
render, owner's browser preview for visual claims) → commit with gates →
verify the remote tip moved. Never claim a historical test was rerun. Report
actual commands and outcomes. `git commit` runs pre-commit gates: colour
ratchet, size ratchet, pin sweeps — a decreasing literal count must be banked
with `scripts/frontend_colour_ratchet.py --adopt` in the SAME commit; stale
pins must be retired in the SAME commit (both registers).

## Checkpoint 2026-10-15 (night) — Backtest ALL available symbols: DONE, landed `4ecc17fb`

Queue item 2 is complete end-to-end. What the next agent must know:

**What landed (`4ecc17fb`, remote-verified):**
- Engine `backtesting/multi_symbol_backtest.py`: `UNIVERSE_TICKERS` = all 17
  catalogue symbols (ticker→display→pip); two latent bugs fixed — the TC log
  demanded USD keys `cost_summary()` never returns (every COMPLETED symbol was
  recorded as failed) and the summary log formatted a possibly-None SE (500 on
  all-fail). Both pinned by regression tests in
  `tests/unit/test_multi_symbol_universe.py` (12 tests).
- API `POST /api/backtesting/multi-symbol`: explicit `symbols` list (max 32,
  beats `extended`), unknown symbol → 400 naming offenders + listing universe,
  plan gate professional (admin/superadmin bypass), response carries
  symbols_requested/ok/failed. `/backtesting/run` untouched (F-138 intact).
- Frontend: `backtestApi.multiSymbol` typed in useApi.ts; Backtest page grew
  an "All available symbols" section — universe fetched from
  `GET /api/trading/symbols` (never hardcoded; new instruments auto-appear),
  all selected by default, category chips with aria-pressed, years + honest
  smoke toggle, pooled metrics (SE renders "unmeasured" when null per F-47),
  per-symbol completed/failed chips, structured refusals. Tests:
  `frontend/src/test/backtest_all_symbols.test.tsx` (6).

**Live-verified against :8000 (owner's "no FIXED without live proof"):**
ALL-17 smoke → 201 in 43.8s, ok=17, failed=[], pooled N=486, se=0.0728, gate
honestly False on synthetic. ALL-17 real → 201 in 0.6s, 17/17 failed reported
per-symbol (sandbox has no market hosts — BY DESIGN, never "fix" with
synthetic outside smoke), se=null, no 500. FOOUSD → 400. trader@ → 403
PLAN_LIMIT_EXCEEDED. Bundle served: `assets/Backtest-*.js` → 200 from :8000.

**Drive-by fixes the coverage gate surfaced (both pre-existing on HEAD):**
- `WalkForwardRequest` never declared `data_frequency` while
  `_walk_forward_execute` used it (since `9dfaec12`) — every walk-forward run
  died AttributeError. Field added; 5 walk-forward honesty tests green.
- `test_se_infinity_on_zero_trades` asserted the OLD dangerous `inf` SE;
  `_sharpe_se` deliberately returns None for N<2 (inf 500'd
  /api/broker/stamp-oanda live 2026-10-14). Test now pins None.

**Traps learned this round (add to your armoury):**
- `git commit … | tail` MASKS the exit code — a failed commit looks green.
  Redirect to a file; echo $?; grep Failed.
- The coverage gate runs scoped pytest per changed module and WILL surface
  pre-existing broken tests adjacent to your change. Fix them in the same
  commit; never `--no-verify`.
- api/backtesting.py is DEBT-registered at 66% in docs/COVERAGE_UNMEASURABLE.txt
  (pre-existing; raise-and-delete is the contract, not permission).
- A static `aria-label` HIDES a button's useful visible text ("Run 3 symbols")
  from role queries and screen readers — prefer visible text as the name.
- `--gain-rgb` chip veils are capped at α 0.06 on page ground
  (status_palette_tokens.test.ts); `--loss-rgb` tolerates 0.10.
- ruff-format hook auto-fixes can conflict with the stash; on rollback, run
  `.venv/bin/ruff format` yourself and re-stage.

**Environment state:** backend `backend-api-server-bcab4447` on :8000 serves
the FIXED code + rebuilt static/ (static/ is gitignored — rebuild with
`cd frontend && npm run build`, never commit it). Redis orphan :6379.
Full frontend suite at commit time: 4441 tests; the only 2 failures were the
two gate tests above, fixed and re-verified green in isolation (16/16) before
commit; a fresh full-suite rerun after the α/aria-label edits is the one
confirmation NOT yet re-run — it only touched literals in Backtest.tsx.

**Next in queue:** item 1 (live page sweep of the 78 components), then item 3
(Orders / Master Control / Super Admin operate-live).

## Checkpoint 2026-10-15 (late night) — page sweep instrument landed, Master Control + Orders operate-live PROVEN

Landed since the night checkpoint: `a77b3739` (sweep instrument + Settings
null crash) and `74b1d5a1` (operate probes + client-side navigation).
Remote tip verified. Queue items 1 and 3 are now substantially DONE.

**The instruments (both gated behind LIVE_SWEEP=1, never run in CI):**
- `frontend/src/test/page_sweep_live.test.tsx` — renders the REAL <App/> at
  all 106 routes against live :8000 with a real superadmin session
  (`api.defaults.adapter = 'http'` — jsdom XHR would CORS-block). Classifies
  CRASH/BLANK/REDIRECT/HTTP_FAIL/PARAM_404, writes
  logs/page_sweep_report.json (gitignored). HONEST_FAILURES allowlist is
  documented inline (walk-forward/latest 404 empty-state, step-up+nuclear
  403 without TOTP, ohlcv/live-price 503 without a market feed). Status-0
  requests whose URL also succeeded in the same visit are aborted duplicate
  fetches, not rot. Run: `cd frontend && LIVE_SWEEP=1 npx vitest run
  src/test/page_sweep_live.test.tsx` (LIVE_SWEEP_FILTER=substr to narrow,
  LIVE_SWEEP_LIMIT=N to cap). **Final state: 100/106 OK + 6 honest PARAM_404
  (detail routes probed with placeholder ids), 0 crashes, 0 blanks,
  0 wrong redirects.**
- `frontend/src/test/master_control_operates_live.test.tsx` — clicks all 24
  Master Control section tabs live (zero SectionErrorBoundary fires), opens
  the kill-switch dialog and CANCELS (confirm pinned disabled until the typed
  phrase; a test never confirms), toggles auto-refresh, and drives Orders
  tabs/filters proving server-scoped query params on the wire
  (status=open, symbol=BTCUSD&side=buy). 4/4 green.

**Real defects fixed this round:**
- Settings crashed for EVERY user without a bio: /profiles/me answers
  bio:null and all ten sections merged `{ ...DEFAULT, ...r.data }` — nulls
  poisoned the string defaults, `form.bio.length` threw, ErrorBoundary took
  the whole page down. Fixed with mergeOverDefaults() in settings/types.ts;
  gate: settings_null_fields_do_not_poison_forms.test.tsx (static pattern
  guard + unit + render against the exact live payload).
- 16 raw `<a href="/route">` hard-navigation anchors across 9 files →
  router <Link> (LandingPage keeps conditional branches for hash
  smooth-scrolls, mailto:, and API-driven cta_href). Gate:
  internal_links_navigate_client_side.test.ts.
- setup.ts jsdom gaps closed for everyone: matchMedia, scrollIntoView,
  IntersectionObserver, full lightweight-charts mock (legacy add*Series,
  Histogram/Bar/Baseline series, createSeriesMarkers with setMarkers).

**Traps learned this round:**
- axios logs query params in `config.params`, NOT `config.url` — a probe
  that only logs url sees every server-scoped filter as absent.
- Conditional JSX branches that each carry a size-bearing className literal
  DOUBLE-COUNT in the size ratchet; hoist the class into one const.
- `<a` followed by a NEWLINE defeats `'<a '` string matching — regex
  `<a(?=[\s>])` or nothing.
- JS arrow bodies `=> ( {cond ? ... : ...} )` are syntax errors — the `{}`
  expression container only exists inside JSX. Drop the braces.
- `cmd | head -1; echo $?` reports head's status. AGAIN. Ratchet checks go
  through `> file; echo $?` or nowhere.
- Tests that render PositionsTable/TransparentOperatorPrototype need
  MemoryRouter now (their Inspect/Exit controls are Links).

**What item 3 still owes (next agent, in order):**
1. `/operations` + `/ai-operations` (Hub surfaces) operate-live probes —
   render is proven, tab/button operation is not yet.
2. The 22 superadmin/* sections inside Settings — same tab-walk treatment as
   Master Control's 24 (they render; their controls are unprobed).
3. Detail routes (orders/:id, positions/:id, alerts/:id, journal/:id,
   profile/:id) with REAL ids — create a paper fixture through the API,
   then probe Inspect→detail→back.
Then queue item 4: AI megapage split, AI pages self-identify, assistant
greets user+role. Everything above it in the queue is DONE.

**Full-suite state at commit:** 4445 passed / 0 failed / 5 skipped (the two
live probes + pre-existing skips); tsc clean; build green; size 1231/96;
colour 425/74. Backend :8000 (`backend-api-server-bcab4447`) still serves
the rebuilt bundle.

### Addendum (`0a1c51b0`) — queue item 3 CLOSED, one sub-item honestly blocked

Operate-live proof now covers: Master Control's 24 sections, the kill-switch
dialog (opens, confirm pinned disabled until the typed phrase, cancel closes
— a test NEVER confirms), auto-refresh, Orders' server-scoped filters proven
on the wire, all five hub routes' distinct card identities, the hub→assistant
navigation, /ai-operations' four supervisor reads (200s), and ALL 53 Settings
tabs through the ?tab= URL contract. Both Select components now key options
with an index suffix (live-data duplicate values made React warn for the
whole walk — "even the little things").

BLOCKED, not skipped: detail routes (orders/:id, positions/:id, journal/:id…)
with REAL ids need a fixture the sandbox cannot produce — the account holds
zero orders (verified live, full scope contract intact) and with no market
feed no order/position can be created naturally. The detail pages render
honest not-found UI on probe ids (PARAM_404 class, 6 routes). When a feed
exists (or a seeded paper fixture is added), extend
master_control_operates_live.test.tsx with an Inspect→detail→back walk.

Queue position for the next agent: item 4 — AI megapage split (Hub surfaces
stay; the AI route family gets proper separate surfaces, AI pages
self-identify as AI, assistant greets user+role). Items 1–3: DONE.

---

## 2026-10-16 (day) — AI hub made real; MA crossover dead-lock; zero-signal honesty

Owner directive: "the AI hub face is just a picture — make it real." Remote tip
after this round: **`ee014153`**.

### What the AI hub is now (frontend/src/pages/AIIntelligence.tsx)

Three truth classes, and nothing else on the page: MEASURED (live endpoint +
source + age), HONESTLY ABSENT ("Unavailable"/"Unmeasured"/"not connected" with
the reason), LOCAL CONFIG (saved views, required-control selections — labeled
"this browser"). The retired theatre (futures board, settlement ids, gate
badges, forecast polyline, "data 1.2s ago") is gone from code and DOM; the
probe asserts both.

Wired for real: Overview metrics ← /ml/health + /trading/brain-state; the chart
← session accumulation of live /trading/prices polls; Futures & Markets ← the
41-symbol price board + /trading/orders; Strategy Lab ← /backtesting/strategies
+ POST /backtesting/run with the engine's scorecard; Approvals/Operations ←
/safe-platform/overview + /supervisor/tasks. Every control acts: instrument,
timeframe, session, 8 evidence chips (real predicates on EngineSignal fields),
search (workspaces/signals/instruments), saved views (localStorage), required
controls (localStorage, annotate measured rows on Overview).

### Backend defects fixed this round

1. **MA crossover CONFIDENCE DEAD-LOCK.** 696 real XAUUSD bars → 29 crossings
   → **0 signals**, served as `completed / 0 trades / 0.00%`. generate_signal()
   only ran ON the crossing bar (MAs equal by construction) while confidence
   came FROM their gap (0.5+gap×10 vs 0.6 threshold) — unreachable. Fix: the
   crossing is confirmed for `confirm_bars` (default 5) days; confidence is
   measured on the current bar; one crossing fires once. Measured after:
   15/29 crossings signalled; 4y window API run = 5 trades, 10 signals,
   Sharpe 5.70, maxDD 9.68%, +80.15%.
2. **Zero signals ≠ zero performance.** BacktestStrategyAdapter counts
   `signals_emitted`; BacktestResult now carries `signals` + a named `notice`
   when a run completes with zero signals; Strategy Lab prints the notice
   instead of a scorecard of zeros. `its8os` and `pullback` still produce none
   on shipped history — they are LABELLED now, not misread. (Backlog: decide
   whether those two strategies' entry logic should be fixed or retired.)
3. **useAICommandCenter handed out AxiosResponse, not payloads.** Every
   measured panel read `undefined` and printed "Unavailable" while the wire was
   green. Unwrapped once in `resolve()`; AIIntelligence is the only consumer.

### Instruments (run these; they are the acceptance evidence)

```
# AI hub live walk (9 tests; includes a page-launched backtest)
cd frontend && LIVE_SWEEP=1 npx vitest run src/test/ai_command_center_operates_live.test.tsx

# backend regressions for the dead-lock + zero-signal notice
PYTHONPATH=. .venv/bin/python -m pytest tests/unit/test_ma_crossover_fires_on_real_history.py tests/unit/test_backtest_surface_is_honest.py -q
```

### Traps learned this round (do not re-discover)

- **Re-provision protocol**: the sandbox can come back at a sibling branch base
  (`a1e4036`) with the branch overlay in the working tree. The overlay equals
  the tip's CONTENT (0 unique insertions) — verify with
  `git diff origin/<branch> --stat` (expect deletions only), then
  `git reset --hard origin/<branch>`. `/tmp` is wiped; `.venv`, `node_modules`,
  `static/`, `.env`, `hopefx.db` are gone and must be rebuilt:
  `.venv` from `requirements.txt` MINUS (torch, stable-baselines3, gymnasium,
  sentence-transformers, shap, ed25519-blake2b, hdwallet→`--no-deps`,
  quickfix—needs C++ headers) + `pytest-asyncio redislite pycryptodome` then
  `scripts/bootstrap_dev.py` → `.env` + db + users.
- **Redis**: `redislite` is not autostarted; run a helper that binds
  127.0.0.1:6379. `.env` ships a `REDIS_PASSWORD` — with a passwordless
  redislite the app logs "AUTH called without any password" and every cache
  path degrades. Set `REDIS_PASSWORD=` (empty) and `REDIS_URL=redis://localhost:6379/0`.
- **jsdom clone crash**: getByRole clones nodes; a button with an inline
  `style="background: var(--x)"` shorthand makes jsdom's shorthand expander
  crash (`Cannot set properties of undefined`). Use `backgroundColor:` for
  solid colours and `backgroundImage:` for gradients in inline styles.
- **type_accuracy_contract**: production code may not use `!` non-null
  assertions on index access — bind with `?? fallback` first. Also, the TS lib
  target has no `Array.prototype.at()`; use explicit index + fallback.
- **Backtest window coverage**: `data/XAUUSD_40Y.csv` covers 2000-08-30 →
  **2026-03-25**; windows that do not overlap it refuse with 422 + remedy
  (that refusal is honest and printed verbatim by the page). The 1-year preset
  ends today, so it overlaps only ~5 months and may produce no confirmations —
  use the 4-year preset when you want measured trades.
- The backend gates API routes until startup completes (503
  "Server is starting up") for ~10-20s after boot — retry, do not diagnose.

### Next for the next agent
Queue item 4 remainder: AI megapage split (14 workspaces currently render inside
one route — surface separation is not started), AI pages self-identify (partially
done: assistant greets; the AI badge work is untouched), then the bops job-console
slice (/ai-operations already runs the real lifecycle — build the typed-manifest
console on top of it), motion pass, and the SuperAdminDashboard slate-*/bg-black
light-mode debt check.

### Addendum (`018a4e3e`) — the AI family identifies itself

- `components/ai/AISurfaceBanner.tsx` (new): AI mark + surface name + measured
  purpose + live ModelRouteBadge, mounted on /intelligence, /ai-assistant,
  /ai-strategy, /ai-chart-dashboard, /ai-chart (chart-bot terminal), /ai-core,
  /ai-operations. It is a labelled `region`, NOT role="status" — pages use
  alert/status for their own banners and a landmark does not shadow them.
- Gate: `ai_surfaces_identify_themselves.test.tsx` (static, 8 tests) + the live
  walk's six-route identity pass. Adding an AI page without the banner fails by
  name. `ModelRouteBadge` degrades to "status unavailable" on a partial api
  module instead of crashing the page (it is now mounted everywhere).
- Test-double rule learned: vitest module mocks THROW on missing exports, so a
  page gaining a new api dependency breaks every test file that mocks
  `../hooks/useApi` partially. When a shared component starts reading a new
  endpoint, grep `vi.mock('../hooks/useApi'` for the affected files and declare
  the export (see the four files patched here).
- Remaining queue for the next agent (unchanged priority): AI megapage split
  (14 workspaces under one route), motion pass, SuperAdminDashboard slate-*/
  bg-black light-mode debt, bops job-console slice on top of /ai-operations,
  and the two still-silent strategies (its8os, pullback) — fix or retire.
