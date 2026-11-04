#!/usr/bin/env node
/**
 * Move the last inline font sizes onto the type-scale tokens.
 *
 * DENSITY-CANNOT-REACH, ADR 0030. The Python codemod
 * (`scripts/frontend_size_codemod.py`) has done the exact substitutions it can do
 * from text since 2026-09; what is left are 108 `fontSize: <number>` literals
 * inside style objects, and it deliberately does not touch them, because a text
 * rewrite cannot tell a React style object from a chart option object that also
 * takes `fontSize` as a number.
 *
 * This does that job with the TypeScript parser, so the distinction is structural
 * rather than textual. A property is converted only when it is provably a DOM
 * style:
 *
 *   - inside a JSX `style={{ … }}` attribute; or
 *   - inside an object literal typed as `CSSProperties` — by its declaration,
 *     by `as`/`satisfies` on the literal itself, or by the return type of the
 *     arrow function producing it (all three shapes are in this tree).
 *
 * An object literal with NO type is where a style object and a chart options
 * object are the same bytes, so it is REPORTED as ambiguous and blocks `--check`
 * instead of being guessed at. The first version of this script converted those,
 * and a `recharts` `{ tick: { fontSize: 12 } }` in a const with no annotation
 * would have rendered a chart with `var(--fs-small)` where it needs a number.
 * A refusal costs one literal that stays counted by the ratchet; a wrong
 * conversion costs a chart.
 *
 * A numeric `fontSize` handed to `recharts`, `lightweight-charts` or any other
 * options object is left exactly where it is and reported, because those take a
 * number and cannot parse `var(--fs-body)`.
 *
 * Two lanes:
 *
 *   1. `fontSize: 12` → `fontSize: 'var(--fs-small)'`, for the values that now
 *      have a step equal to them at the default tier. Equal at the default tier
 *      is the anchor: nothing moves for anybody, and the other two tiers can
 *      finally reach it.
 *   2. an icon wrapper — `<div style={{ fontSize: 36 }}><Icon size="1em" /></div>`
 *      → `<div><Icon size={36} /></div>`. This is not a substitution onto a token
 *      and it must not be one: the literal sizes a glyph, and `fontSize` is only
 *      the lever a glyph has. The SVG takes the size directly, which is the same
 *      pixels and one less thing that only works by inheritance.
 *
 * Usage (from `frontend/`):
 *
 *   node scripts/fontsize_to_tokens.cjs --check    # report, write nothing
 *   node scripts/fontsize_to_tokens.cjs --apply    # rewrite in place
 *
 * `--root <dir>` scans somewhere other than `frontend/src`; the tests use it.
 */

'use strict';

const ts = require('typescript');
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src');

/** Values that now have a step equal to them at the default (`promax`) tier. */
const MAP = {
  '10': '--fs-nano',
  '11': '--fs-tiny',
  '11.5': '--fs-label',
  '12': '--fs-small',
  '12.5': '--fs-caption',
  '13': '--fs-body',
  '14': '--fs-body-lg',
  '15': '--fs-value',
  '17': '--fs-title',
  '21': '--fs-head',
  '28': '--fs-hero',
  '34': '--fs-display-sm',
  '38': '--fs-display',
  '52': '--fs-display-lg',
};

const ICON_FLOOR = 28;

function tsxFies(dir) {
  const out = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...tsxFies(p));
    else if (entry.name.endsWith('.tsx')) out.push(p);
  }
  return out;
}

function isNumericLiteral(node) {
  return ts.isNumericLiteral(node);
}

const SATISFIES = ts.SyntaxKind.SatisfiesExpression;

/** Where does this property assignment live? */
function contextOf(node, sf) {
  let p = node.parent;
  let depth = 0;
  while (p && depth++ < 12) {
    // `{ … } as React.CSSProperties` and `{ … } satisfies CSSProperties` type
    // the literal itself, which is how a `const s = { … }` style table declares
    // each entry. Without this the walk reached the untyped variable and called
    // a correctly typed style object ambiguous.
    if (ts.isAsExpression(p) || p.kind === SATISFIES) {
      if (p.type.getText(sf).includes('CSSProperties')) return 'typed-style-object';
    }
    // An arrow whose RETURN type is CSSProperties — `const badge = (v: string):
    // CSSProperties => ({ … })`. The variable carries no type, so the walk must
    // read the function's annotation before it reaches the declaration.
    if (ts.isFunctionLike(p)) {
      const type = p.type ? p.type.getText(sf) : '';
      if (type.includes('CSSProperties')) return 'typed-style-object';
    }
    if (ts.isJsxAttribute(p)) return 'jsx-style';
    if (ts.isVariableDeclaration(p)) {
      const type = p.type ? p.type.getText(sf) : '';
      return type.includes('CSSProperties') ? 'typed-style-object' : 'untyped-style-object';
    }
    if (ts.isCallExpression(p)) return 'call-argument';
    if (ts.isClassDeclaration(p) || ts.isFunctionDeclaration(p)) return 'class-or-function';
    p = p.parent;
  }
  return 'unknown';
}

/**
 * An icon wrapper: `fontSize` sizing a glyph that could carry its own size.
 *
 *   <div style={{ fontSize: 36 }}><Link2 size="1em" /></div>
 *     ->  <div><Link2 size={36} /></div>
 *
 * The literal is not moved onto a token, and must not be: it sizes a glyph, and
 * `fontSize` is only the lever a glyph has. The SVG takes the number directly —
 * the same pixels, without depending on inheritance to arrive.
 *
 * The wrapper's style attribute is removed when `fontSize` was its only property;
 * otherwise just that property is removed, so a wrapper that also colours or
 * spaces something keeps doing it.
 */
function iconWrapperEdit(node, sf, text) {
  const attributes = node.parent; // JsxAttributes
  if (!attributes || !ts.isJsxAttributes(attributes)) return null;
  const object = node.initializer;
  if (!object || !ts.isJsxExpression(object) || !object.expression) return null;
  const literal = object.expression;
  if (!ts.isObjectLiteralExpression(literal)) return null;

  const index = literal.properties.findIndex(
    (prop) => ts.isPropertyAssignment(prop) && prop.name.getText(sf) === 'fontSize',
  );
  if (index < 0) return null;
  const prop = literal.properties[index];
  if (!isNumericLiteral(prop.initializer) || Number(prop.initializer.getText(sf)) < ICON_FLOOR) return null;

  const opening = attributes.parent;
  if (!opening) return null;
  const element = opening.parent;
  if (!element || !ts.isJsxElement(element)) return null;
  const children = element.children.filter((c) => !(ts.isJsxText(c) && !c.getText(sf).trim()));
  if (children.length !== 1) return null;

  const icon = children[0];
  // An icon is usually self-closing (`<Link2 size="1em" />`), which is a
  // JsxSelfClosingElement rather than a JsxElement — the first version of this
  // lane required the latter and therefore matched nothing at all.
  const openingElement = ts.isJsxElement(icon)
    ? icon.openingElement
    : ts.isJsxSelfClosingElement(icon)
      ? icon
      : null;
  if (!openingElement) return null;

  const sizeAttr = openingElement.attributes.properties.find(
    (a) => ts.isJsxAttribute(a) && a.name.getText(sf) === 'size',
  );
  if (!sizeAttr || !sizeAttr.initializer || !ts.isStringLiteral(sizeAttr.initializer)) return null;
  if (sizeAttr.initializer.text !== '1em') return null;

  const edits = [
    {
      from: sizeAttr.initializer.getStart(sf),
      to: sizeAttr.initializer.getEnd(),
      text: `{${prop.initializer.getText(sf)}}`,
    },
  ];

  if (literal.properties.length === 1 && attributes.properties.length === 1) {
    // The whole ` style={{ fontSize: N }}` goes.
    edits.push({ from: node.getStart(sf), to: node.getEnd(), text: '' });
  } else {
    // Remove just this property and one adjacent comma.
    let from = prop.getStart(sf);
    let to = prop.getEnd();
    if (text.slice(to, to + 2).startsWith(',')) {
      to += 1;
      while (text[to] === ' ') to += 1;
    } else {
      const before = text.slice(0, from);
      const comma = before.lastIndexOf(',');
      if (comma >= 0 && before.slice(comma + 1).trim() === '') from = comma;
    }
    edits.push({ from, to, text: '' });
  }
  return { edits, size: prop.initializer.getText(sf) };
}

function processFile(file, apply) {
  const text = fs.readFileSync(file, 'utf8');
  const sf = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const edits = [];
  const report = { converted: [], icons: [], skipped: [], unmapped: [], ambiguous: [] };

  function visit(node) {
    if (ts.isJsxAttribute(node) && node.name.getText(sf) === 'style') {
      const icon = iconWrapperEdit(node, sf, text);
      if (icon) {
        edits.push(...icon.edits);
        report.icons.push(
          `${path.relative(SRC, file)}:${sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1} ${icon.size}px`,
        );
        return;
      }
    }

    if (ts.isPropertyAssignment(node) && node.name.getText(sf) === 'fontSize' && isNumericLiteral(node.initializer)) {
      const value = node.initializer.getText(sf);
      const context = contextOf(node, sf);
      const line = sf.getLineAndCharacterOfPosition(node.initializer.getStart(sf)).line + 1;
      const where = `${path.relative(SRC, file)}:${line}`;
      if (context === 'call-argument' || context === 'class-or-function') {
        report.skipped.push(`${where} (${value}px in ${context})`);
      } else if (context === 'untyped-style-object' || context === 'unknown') {
        report.ambiguous.push(`${where} (${value}px in an object with no CSSProperties type)`);
      } else if (!MAP[value]) {
        report.unmapped.push(`${where} (${value}px)`);
      } else {
        edits.push({
          from: node.initializer.getStart(sf),
          to: node.initializer.getEnd(),
          text: `'var(${MAP[value]})'`,
        });
        report.converted.push(`${where} (${value}px → ${MAP[value]})`);
      }
    }
    ts.forEachChild(node, visit);
  }
  visit(sf);

  if (apply && edits.length) {
    // Reverse order, so earlier offsets stay valid.
    edits.sort((a, b) => b.from - a.from);
    let out = text;
    for (const edit of edits) out = out.slice(0, edit.from) + edit.text + out.slice(edit.to);
    fs.writeFileSync(file, out);
  }
  return report;
}

function main(argv) {
  const apply = argv.includes('--apply');
  const check = argv.includes('--check') || !apply;
  // `--root <dir>` exists so the tests can drive this against a throwaway tree,
  // the same way the Python codemods are tested, rather than only against the
  // real one where a wrong conversion is already applied by the time you look.
  const rootIx = argv.indexOf('--root');
  const root = rootIx >= 0 && argv[rootIx + 1] ? path.resolve(argv[rootIx + 1]) : SRC;
  const totals = { converted: 0, icons: 0, skipped: [], unmapped: [], ambiguous: [] };
  for (const file of tsxFies(root)) {
    const report = processFile(file, apply);
    totals.converted += report.converted.length;
    totals.icons += report.icons.length;
    totals.skipped.push(...report.skipped);
    totals.unmapped.push(...report.unmapped);
    totals.ambiguous.push(...report.ambiguous);
  }

  const verb = apply ? 'converted' : 'would convert';
  console.log(`fontsize_to_tokens: ${verb} ${totals.converted} literal size(s) and ${totals.icons} icon wrapper(s)`);
  if (totals.skipped.length) {
    console.log(`\nLeft alone — these take a number, not a var():`);
    for (const line of totals.skipped) console.log(`  ${line}`);
  }
  if (totals.ambiguous.length) {
    console.log(`\nAmbiguous — an object literal with no CSSProperties type; a style object and a`);
    console.log(`chart options object are the same bytes here, so annotate the style and re-run:`);
    for (const line of totals.ambiguous) console.log(`  ${line}`);
  }
  if (totals.unmapped.length) {
    console.log(`\nNo step equals these yet; they need a scale decision:`);
    for (const line of totals.unmapped) console.log(`  ${line}`);
  }
  if (check && (totals.converted || totals.icons || totals.unmapped.length || totals.ambiguous.length))
    return 1;
  return 0;
}

module.exports = { main, processFile, contextOf, iconWrapperEdit };

if (require.main === module) {
  process.exit(main(process.argv.slice(2)));
}
