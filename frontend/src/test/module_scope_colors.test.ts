/**
 * Nothing resolves a colour before the theme exists.
 *
 * `tokenColor()` returns a concrete colour string, and a module-scope
 * initializer is evaluated **once**, while the bundle is still loading. Two
 * things were frozen by that:
 *
 *   const s:          React.CSSProperties = { label: { color: tokenColor('--text-dim') } };   // 58 calls
 *   const FOLD_COLORS = [tokenColor('--link'), …];                                           // 17 calls
 *
 * The first is an ink/ground that never follows a theme toggle; the second is a
 * chart palette that keeps the previous theme's series colours until the
 * component remounts. Both were measured on the light pass — `#8d9399` (the dark
 * `--text-muted`) as a `select` ink on a light card, `#8d9399` again on
 * `/custom-indicators`, and a dark default ink on `/ai-chart`'s loading state
 * before the panel behind it painted.
 *
 * The fix has two halves and this file guards both:
 *   1. module scope holds no resolved colour: style maps use `var(--token)` (the
 *      browser re-resolves it on every paint) and canvas palettes are functions
 *      called where they are drawn;
 *   2. `index.html` applies the persisted theme *before* the bundle script, so
 *      even a lazily-imported module cannot read the default palette on a
 *      light-theme load.
 *
 * The scan uses the same TypeScript parse the codemod
 * (`audit-2026-10/codemod_module_scope_colors.py`) used, so the gate and the
 * fixer cannot disagree about what "module scope" means. Proven able to fail:
 * restoring one `var(--x)` to `tokenColor('--x')`, and deleting the `index.html`
 * script, each turn this file red.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { resolve, join } from 'node:path';
import ts from 'typescript';

const SRC = resolve(__dirname, '..');
const INDEX_HTML = resolve(SRC, '..', 'index.html');

function walk(dir: string, out: string[] = []): string[] {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path, out);
    else if (/\.tsx?$/.test(path) && !path.includes(`${'/'}test/`)) out.push(path);
  }
  return out;
}

interface Offender { file: string; line: number; name: string; calls: number }

/** A top-level `const NAME = [ … ]` / `= { … }` that resolves a colour while it builds. */
function moduleScopePalettes(): Offender[] {
  const found: Offender[] = [];
  for (const file of walk(SRC)) {
    const source = readFileSync(file, 'utf8');
    const sf = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
    for (const stmt of sf.statements) {
      if (!ts.isVariableStatement(stmt)) continue;
      for (const decl of stmt.declarationList.declarations) {
        const init = decl.initializer;
        if (!init) continue;
        if (!ts.isArrayLiteralExpression(init) && !ts.isObjectLiteralExpression(init)) continue;
        let calls = 0;
        const visit = (node: ts.Node) => {
          if (ts.isCallExpression(node) && node.expression.getText(sf) === 'tokenColor') calls += 1;
          ts.forEachChild(node, visit);
        };
        visit(init);
        if (calls) {
          found.push({
            file: file.slice(SRC.length + 1),
            line: sf.getLineAndCharacterOfPosition(decl.getStart()).line + 1,
            name: decl.name.getText(sf),
            calls,
          });
        }
      }
    }
  }
  return found;
}

describe('no colour is resolved before the theme is known', () => {
  it('holds no tokenColor() call in a module-scope palette or style map', () => {
    const offenders = moduleScopePalettes();
    expect(
      offenders.map((o) => `${o.file}:${o.line} ${o.name} (${o.calls})`),
      'module-scope data resolved a colour at import time — use a var() reference for '
        + 'CSS, or a function called where the value is drawn for a canvas',
    ).toEqual([]);
  });

  it('applies the persisted theme before the bundle script in index.html', () => {
    const html = readFileSync(INDEX_HTML, 'utf8');
    const script = html.indexOf("localStorage.getItem('hopefx-theme')");
    const bundle = html.indexOf('<script type="module"');
    expect(script, 'index.html no longer applies the persisted theme itself — a '
      + 'light-theme load would resolve module-scope colours against the dark '
      + 'default').toBeGreaterThan(-1);
    expect(script).toBeLessThan(bundle);
    expect(html).toContain("document.documentElement.setAttribute('data-theme'");
  });

  it('keeps the pre-bundle script and ThemeContext on one storage key', () => {
    // Two readers of the same preference that drift apart produce a load that
    // paints one theme and then switches to the other.
    const context = readFileSync(resolve(SRC, 'components/ThemeContext.tsx'), 'utf8');
    const key = /const STORAGE_KEY = '([^']+)'/.exec(context)?.[1];
    expect(key, 'ThemeContext must declare its storage key literally').toBeTruthy();
    expect(readFileSync(INDEX_HTML, 'utf8')).toContain(`localStorage.getItem('${key}')`);
  });
});
