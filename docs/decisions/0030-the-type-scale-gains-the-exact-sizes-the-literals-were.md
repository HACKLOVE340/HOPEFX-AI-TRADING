# 0030. The type scale gains the exact sizes the literals were, and an icon carries its own size

- Status: accepted
- Date: 2026-11-04

## Context

ADR 0029 bound every numeric spacing key to `var(--dsp-*)` and took
`DENSITY-CANNOT-REACH` from 1,154 unreachable sizes to **109** — all of them inline
`fontSize: <n>` literals. They were left on purpose, because a literal pixel is not
in the cascade and every one of them sat *between* type-scale steps:

| literal | sites | nearest steps | gap |
| --- | --- | --- | --- |
| 12.5px | 25 | `--fs-label` 11.5 / `--fs-body` 13 | 1.0 both ways |
| 12px | 15 | `--fs-label` 11.5 / `--fs-body` 13 | 0.5 / 1.0 |
| 13px | 14 | already `--fs-body` | — |
| 10px | 13 | `--fs-micro` 10.5 | 0.5 |
| 11px | 11 | `--fs-micro` 10.5 / `--fs-label` 11.5 | 0.5 both ways |
| 32px | 13 | `--fs-hero` 28 / `--fs-display-sm` 34 | 4 / 2 |
| 10.5 / 11.5 / 13 / 14 / 15 / 17 / 21 / 25 / 28 / 34 / 38 / 40 / 48 / 52 / 56 | 1–6 each | mixed | mixed |

So there were two decisions and not one. First, whether the scale should gain a
step equal to each between-step literal (five of them) or whether those literals
should round. Second, what to do with the band at and above 28px, which the
ratchet had classified since 2026-09 as *glyph* (an emoji sized by `fontSize`), *
*icon** (`<Icon size="1em"/>` inside a sized wrapper), or **type**.

The owner was asked, and chose: **add the exact steps** — 12.5, 12, 11, 10, and
25, which was found during the work — because the anchor that makes the whole
`DENSITY-CANNOT-REACH` fix safe is that **nothing moves at the default tier**, and
rounding 109 sites by up to one pixel each is exactly the thing the anchor forbids.

## Options considered

- **Round each literal to the nearest existing step.** Costs: 109 sites move by
  0.5–4px at the default density. It also makes the change unreviewable in the way
  that matters — a reviewer cannot tell a rounding slip from a real design change —
  and it silently re-decides every badge and caption. Rejected by the owner.
- **Derive each literal from a neighbouring step** — `calc(var(--fs-micro) - 0.5px)`,
  the shape `--fs-plane-label` already uses. Costs: the derived value inherits the
  neighbour's *tier delta* rather than its own, so `ultra` would move a 12.5px
  caption by whatever `--fs-micro` moves, and the small end of the scale becomes
  arithmetic nobody can read. Two of these already exist as a stopgap
  (`--fs-plane-*`); adding nine more would make the pattern the scale.
- **Add an exact step per literal value** (chosen). Costs: a crowded small end —
  10, 10.5, 11, 11.5, 12, 12.5, 13, 14, 15 — and at `ultra` two of them converge
  (10 and 10.5 both land on 10). That is what "dense" means at the small end, and
  the alternative was moving 109 call sites.
- **Keep the icon wrappers as `<div style={{fontSize: 32}}><Icon size="1em"/></div>`.**
  Costs: the size only arrives through inheritance, the wrapper exists for nothing
  else, and the literal stays outside the cascade so the ratchet keeps counting a
  size that was never going to be density-aware.

## Decision

`frontend/src/index.css` gains six steps in all three tiers — `--fs-nano` (10),
`--fs-tiny` (11), `--fs-small` (12), `--fs-caption` (12.5), `--fs-body-lg` (14) and
`--fs-title-lg` (25). At `promax`, the default tier, each equals the literal it
replaces, so the swap is pixel-identical for every user on the default density.
`ultra` and `comfortable` move as `--fs-body` already did (10 → 9/11, 12 → 11/13,
14 → 12.5/16, 25 → 23/29).

`frontend/scripts/fontsize_to_tokens.cjs` does the rewrite with the TypeScript
parser rather than text, because a text rewrite cannot tell a React style object
from a `recharts` option object that also takes a numeric `fontSize`. A property is
converted only when it is provably a DOM style: inside JSX `style={{…}}`, inside an
object typed `CSSProperties` by its declaration, by `as`/`satisfies`, or by the
return type of the arrow producing it. An object literal with **no** type is
reported as ambiguous and blocks `--check` — a style object and a chart options
object are the same bytes there, and a refusal costs one counted literal while a
wrong conversion costs a chart.

A second lane handles the icon wrappers: `<div style={{fontSize: N}}><Icon size="1em"/></div>`
becomes `<Icon size={N}/>` for N ≥ 28, and a wrapper that also carries colour or
layout keeps those properties. The literal sizes a glyph; `fontSize` was only the
lever a glyph had. The same pixels, without depending on inheritance to arrive, and
the wrapper — which existed only to hold the size — goes with it.

The ratchet baseline is emptied. `scripts/frontend_size_ratchet.py` counts zero
unreachable sizes and `docs/FRONTEND_SIZE_DEBT.json` records `"files": {}`; a file
reaching zero is *deleted* from the record, and the record as a whole reaching zero
is a state the check must pass rather than treat as a missing baseline (the defect
`frontend_emoji_ratchet.py` hit at F175, fixed the same way: `None` for absent,
`{}` for recorded zero).

## Consequences

Easy: the density control now reaches every size in the interface — 1,154 → 0. A
new inline pixel fails a gate instead of joining a backlog, and the display band
(`≥ 28px`) is empty, so no future token has to be minted to reach a site that an
SVG could size for itself.

Hard: the small end of the type scale is crowded, and the difference between
`--fs-nano` and `--fs-micro` (10 vs 10.5) is a real distinction that a reader has to
learn. At `ultra` they converge, which is tolerable but wants a browser pass. And
0 as a baseline means the ratchet now has no slack: the next inline size blocks
immediately, which is the point, but it also means a deliberate exception has to be
argued as an ADR rather than absorbed.

## Evidence

- `python scripts/frontend_size_ratchet.py --check` — **0 unreachable size(s)
  across 0 files** (was 1,154 before ADR 0029, 109 after it); display band 0 glyph,
  0 icon, 0 type.
- `node frontend/scripts/fontsize_to_tokens.cjs --check` — **would convert 0 literal
  size(s) and 0 icon wrapper(s)** (ran `--apply` once: 73 literals + 27 icon
  wrappers; 6 function-returned badge styles, 2 icon wrappers and 1 title by hand:
  73 + 27 + 9 = the 109 the baseline held).
- `tests/unit/test_fontsize_codemod_only_touches_styles.py` — 16 cases against
  throwaway trees via `--root`: JSX style, `CSSProperties` declaration, `as`
  assertion, arrow return type, no-type → ambiguous, call argument → untouched,
  arithmetic → untouched, unmapped value → blocks, icon wrapper with and without
  other properties, `JsxElement` and self-closing icons, non-`1em` child untouched,
  clean tree exits 0, and the live tree has nothing left.
- `tests/unit/test_frontend_size_ratchet.py` — 33 cases, including the new
  recorded-zero and truncated-baseline cases, and the live display band asserted
  empty.
- `npx tsc --noEmit` clean; `frontend` 262 test files / 3,561 tests pass;
  `vite build` succeeds.
- Row `type_scale_reaches_every_literal` in `docs/GATE_EVIDENCE.toml`, with its
  mutation.
