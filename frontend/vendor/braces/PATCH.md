# Private braces depth patch — GHSA-vfj7-8cjw-p6xm

This is **braces 3.0.3 plus a HOPEFX-maintained security patch**, versioned
`3.0.3-hopefx.1`. It is not a published upstream patched release. The original
MIT licence is retained in `LICENSE`. HOPEFX additions follow the repository
AGPL-3.0 licence (`LICENSE-AGPL`); neither upstream copyright nor notice is removed.
Upstream file hashes and tag identity are
in `UPSTREAM.json`.

## Why not a forced Tailwind upgrade?

On 2026-10-15 npm's latest braces release is still 3.0.3 and the advisory lists
no patched version. The automatic remediation proposes Tailwind 4. A trial in a
copied frontend compiled but changed the trade page's spacing and theme colours.
It was not adopted. We preserve the current compiler and actual design instead.

## What changes

- Before the parser pushes **either** a brace or a parenthesis container, a
  non-configurable structural-depth budget reserves room for the leaf node.
- `compile`, `expand`, and `stringify` inspect caller-supplied AST child edges
  **iteratively**, before entering any recursive walker.
- Maximum root-to-leaf AST depth is 64 (root depth zero). Up to 63 nested
  containers are accepted. Exceeding the budget raises `SyntaxError` with code
  `ERR_BRACES_DEPTH`, never an exhausted JavaScript stack.
- Parent/prev links are ignored by the inspection; child cycles cannot run
  indefinitely because their depth increases. Escaped/quoted braces remain
  ordinary text; the upstream length limit, range limit, expansion order and
  normal parsing semantics are unchanged.
- Caller options cannot raise or disable this budget. This is a build-tool input
  constraint, not a replacement for callers handling invalid-pattern errors.

Only `lib/parse.js`, `lib/compile.js`, `lib/expand.js`, `lib/stringify.js`, the new
`lib/depth-guard.js` and package metadata differ from the upstream runtime.
`index.js`, constants, utils and the MIT licence are byte-identical to the
upstream tag. Never edit vendored files as an unrecorded node_modules patch.

## Proof and maintenance

`src/test/braces_depth_security.test.ts` exercises the actual installed package,
its transitive consumers, deep strings under the original 10,000-character
limit, parentheses, direct/cyclic ASTs, option bypasses, and benign syntax.
The 12 unmodified upstream fixture files are run by
`src/test/braces_upstream_compatibility.test.ts` against this package (765 cases).
The Node adapter supplies the test globals without installing obsolete Mocha;
Bash is required for the native expansion comparisons in the Linux CI harness. Build and
browser stylesheet differential checks must show no visual regression.

**Audit coverage warning:** npm's registry advisory service does not assess the
contents of local/file dependencies. A zero npm report alone does not certify
this patch. The local source-integrity and exploit/compatibility controls are
required in addition. Keep this warning in every closure claiming remediation.

When upstream publishes a real fix, replace this override only after reproducing
the negative cases, passing compatibility/build checks and removing the private
patch in the same reviewed change. Do not relabel this copy as an official 3.0.4.

## Installation contract

The root frontend declares `braces: file:vendor/braces` as a direct development
dependency and overrides transitive requests with `$braces`. The indirection is
intentional: bare `file:vendor/braces` overrides resolve relative to each parent
under npm 10 and create broken links. All consumers must resolve the same private
package. `npm ci` is tested in an isolated copy; no postinstall patch or lifecycle
script is required. The normal upstream package is not silently patched in place.
