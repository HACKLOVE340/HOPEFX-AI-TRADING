# 0029. Numeric spacing reads the density scale, anchored to the rem it replaced

- Status: accepted
- Date: 2026-11-04

## Context

`DENSITY-CANNOT-REACH` (P2, Frontend) has been the correction register's only
`OPEN` entry. `PageSurface` stamps `data-density` on every route, `index.css`
specifies three tiers across eleven tokens each, and the control changed almost
nothing: a literal pixel is not in the cascade, and Tailwind's numeric spacing
utilities compile to fixed rems.

Measured 2026-11-04: **1,045** numeric spacing utilities and **109** inline
`fontSize` literals against **53** token-reading utilities. The colour side
already had a codemod and a ratchet; the size side had a codemod that stopped when
what remained needed a decision rather than a substitution.

The owner was asked, and chose: convert to tokens, anchored so the default density
tier is byte-identical, with the ratchet baseline dropping per pass and the register
closing itself when the probe finds nothing unreachable.

## Options considered

- **Codemod each utility at each call site** (`p-4` → `p-s4`). Costs: 1,045 edits,
  a different token scale, and `--sp-4` is 12px where `p-4` was 16px, so every page
  moves at the default tier — which the anchor forbids.
- **Leave spacing out of scope** (the codemod's original position: padding is not
  a type scale and one token retunes four things). Costs: the register stays open
  and the control stays dead on the largest half of the interface.
- **Bind the numeric keys to tokens in the Tailwind config** (chosen). Zero call
  sites change. `p-4` still reads `p-4`; it now compiles to
  `padding: var(--dsp-4)`.

## Decision

`frontend/tailwind.config.ts` binds every numeric spacing key the application uses
— `0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 5, 6, 7, 8, 10, 12, 24` — to
`var(--dsp-<key>)`. `index.css` declares those steps at three tiers: at `promax`
(the default) each is `key × 4px`, which is exactly the rem the key compiled to at
the 16px root, so **nothing moved**; `ultra` scales by 0.75 and `comfortable` by
7/6, the same ratios `--sp-4` already used (12 → 9 and 12 → 14), so the two
spacing scales stay in proportion.

`scripts/frontend_size_ratchet.py` now counts a numeric utility as reachable only
when the config binds its key. An unbound key is counted, blocks, and fails closed
when the config cannot be read — the gate cannot be satisfied by deleting the file
it reads.

The inline `fontSize` half is **not** converted. Those literals sit between
type-scale steps (12.5, 12, 11, 10), so converting one either needs a new step
equal to it — a scale-shape decision — or moves a pixel at the default tier, which
the anchor forbids. The ratchet baseline was adopted at 109 so that half cannot
grow while that decision is made, and the register now reports `PARTIAL` with that
remainder named, instead of `OPEN` against a number that no longer describes the
spacing half.

## Consequences

Easy: the density control now reaches 1,045 of the 1,154 sizes it could not reach
before, with no call-site churn and no pixel movement at the default tier. The
binding is one table, so a new numeric utility is a visible addition rather than a
silent escape.

Hard: at `ultra` and `comfortable` the interface now genuinely changes, including
`w-*`/`h-*` derived from spacing — which is the intent, but it is the first time
those tiers have had this much reach, and it wants a browser pass on a narrow
screen rather than a jsdom assertion. 109 inline `fontSize` literals remain and
need an owner decision on the shape of the type scale.

## Evidence

- `tests/unit/test_numeric_spacing_reaches_the_density_scale.py` — 6 cases: the
  binding, a step in all three tiers, the byte-identical anchor, tier direction,
  the ratchet counting an unbound key, and the fail-closed read.
- `python scripts/frontend_size_ratchet.py --check` — 109 unreachable (was 1,154),
  baseline adopted at 109.
- `frontend`: 262 test files, 3,561 tests pass; `vite build` succeeds and the
  compiled stylesheet emits `.p-4{padding:var(--dsp-4)}` with `--dsp-4: 16px` at
  `:root`, 12px at `ultra`, 18.5px at `comfortable`.
- Row `numeric_spacing_reads_the_density_scale` in `docs/GATE_EVIDENCE.toml`, with
  its mutation.
