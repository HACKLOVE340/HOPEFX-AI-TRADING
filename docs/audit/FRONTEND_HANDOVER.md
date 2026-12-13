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

Measured 2026-12-13: **83 of 87 routed pages reach live data** — 78 in their own
file, 5 through a child or the store. The four with nothing behind them are
`DocsPage`, `PrivacyPolicy` and `TermsAndRiskDisclosure`, which are documents,
and `WorkspacePrototype`, a dev-only layout prototype whose values are
placeholders. (2026-09-15 read 70 of 73, with the three documents static.)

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
* it reported `DocsPage` and `WorkspacePrototype` as wired again on 2026-12-13,
  through type-only imports: `store/index.ts` annotates `turns` with
  `import('../components/chat/core/types').ChatTurn[]`, and that file does
  `import type { ChatToolOutcome }` from a module that reaches a chat card
  calling `aiAssistantApi`. TypeScript erases both before anything runs, so the
  walk no longer follows `import type` / `export type` or a type query.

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

## 2026-10-20 — spatial AI Hub on the current Arena line

The user-approved spatial redesign lives in the existing Super Admin `/ai` Hub on branch `arena/eeb9ce1b-hopefx-ai-trading`, based on Arena tip `9975187`. The complete implementation, route/data boundaries, verification record and remaining work are in [`docs/ai/AI_HUB_SPATIAL_REDESIGN_HANDOVER.md`](../ai/AI_HUB_SPATIAL_REDESIGN_HANDOVER.md). The five capsules and seven architecture destinations navigate to real app workspaces; the page remains read-only and retains the existing `/ai` guard.

The prior caution “do not replace the procedural head with Three.js” remains valid for shared `PresenceCore` and trading-page surfaces. This is a page-scoped, lazy-loaded spatial scene; it does not replace the shared head. The 3D canvas is decorative/`aria-hidden`; semantic controls and drill-downs remain DOM-based. The visual background is a static concept image plus procedural orbital/citadel geometry, not a complete 3D city model.

Preserve the exact D5 policy: the Hub endpoints remain Super Admin role-gated but not TOTP-gated by owner decision; the existing `api/superadmin/*` operations routes now enforce TOTP and keep the verified claim across refresh. `/ai-core` remains separately Admin/Super Admin. No deployment was performed.


---

## 2026-11-09 - the AI command centre stopped printing figures nothing measured

`frontend/src/pages/AIIntelligence.tsx` rendered literals as if live, beside LIVE / READY badges: `GC JUN26 2,381.40`, `XAUUSD 2,379.88`, `rollover 11d`, `DRIFT 0.18σ`, `LEAKAGE CHECK PASS`, scorecard `1.84 R` / `8.6%` / `+0.42R` / `0.13R` / `2 of 2 required`, a 24-point forecast polyline under a consensus-percentage badge, `LIVE TICKS`, required-controls `fresh · 1.2s` / `complete` / `paper-safe` / `2 pending`, header `data 1.2s ago` and a `PAPER MODE` badge, settlement ids `TRD-20418` / `FUT-0097`, an operations timeline asserting a completed assessment and a verified heartbeat, and a `5 selected` strategy count. None read a source.

Each now comes from `frontend/src/lib/aiIntelligenceLive.ts` (pure functions: a value, or `Unavailable` with the reason):

| Was | Now |
|---|---|
| spot price, LIVE badge | `GET /trading/prices` quote; `market_live` / `stale` / `paper_only` / `age_s` decide the label; a paper reference is never "live" |
| futures / options rows, settlement queue | `Unavailable` - no futures, chain or settlement source exists |
| `DRIFT 0.18σ` | `GET /ml/drift/status` `drift_z_max` vs `drift_z_threshold`. The server initialises z to 0.0 before the window fills, so an exact zero is "no reading", not `0.00σ` (admin role; a refusal reads Unavailable) |
| `1.84 R`, `8.6%`, ... | latest completed `GET /backtesting/walk-forward` summary: OOS Sharpe, OOS return, worst-fold drawdown, folds completed; calibration from `/ml/health`; expectancy, slippage, approval quorum are Unavailable (not served) |
| required controls | market data from quote age, model evidence from `/ml/health`, risk from `/trading/risk` (`available:false` is not a reading), approvals and settlement Unavailable |
| `PAPER MODE`, `Mode: Paper` | `BRAIN: <mode>` from `/trading/brain-state`, or Unavailable; the mode selector is gone |
| forecast chart | removed: no timestamped prediction series is served. The surface shows the quote or says there is none |

Guard: `frontend/src/test/ai_pages_show_no_fake_live_figures.test.ts` greps `pages/AI*`, `pages/Intelligence*`, `components/ai`, `components/intelligence` and `hub` for the known-fake literals (add to its list, never remove) and unit-tests the derivations. The checker reads source text, so a comment quoting a fake trips it - reword the comment. `hub/presenceDemo.ts` is exempt because it is badged "demo evidence - not live" and the test asserts the label stays. The sweep of the other AI pages and components found no further hard-coded live figures.

## 2026-11-09 - CommandCenter is a selectable Presence layout

Owner decision: the `CommandCenter` composition, which no production caller could
render, is now the second layout of the AI Core Presence tab (superadmin only),
beside the default artwork stage. Switch: "Presence layout" group in the stage
header (`hub/presence/LayoutSwitch.tsx`, `aria-pressed`, keyboard operable).
Choice order: `?layout=command|stage`, then localStorage
`hopefx.presence.layout` (guarded), then the stage (`lib/presenceLayout.ts`).
Fixed on the way: the panel layer was not a CSS grid (panels stacked over the
figure), and two corner labels claimed unmeasured state ("secure channel",
"paper execution"); both removed and added to the fake-literal list, which now
also scans `hub/presence/`. Evidence:
`docs/ai/presence-evidence/2026-11-09-command-center-layout.png`,
`npx vitest run src/test/presence_layout_switch.test.tsx`.
