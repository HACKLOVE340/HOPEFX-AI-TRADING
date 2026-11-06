/**
 * A media element's refusal must be shown, not swallowed.
 *
 * `HTMLMediaElement.play()` reports its failure **only** on the returned promise.
 * The element fires no `error` event for an autoplay-policy refusal, an aborted
 * load or an unsupported source, so `void el.play().catch(() => undefined)` leaves
 * the operator with a paused panel and no reason — measured in this codebase as an
 * owner defect (2026-10-13), fixed first in the hub's media player
 * (`hub/VizMarks.tsx`, which now names the refusal: `setPlayRefusal({ name })`).
 *
 * Two shapes count as handled:
 *   * `await el.play()` — the rejection propagates to the caller, which is where
 *     the reason is displayed (`StepUpAuthorization` throws it into the step-up
 *     screen's own error state);
 *   * `el.play().catch(err => …)` whose handler does something with `err`.
 *
 * A declared exception must say why, on the call site or the line above:
 *
 *     // play-refusal-ok: frames still flow; refusing here turns a policy into a
 *     // broken feature                              (hub/useHandGestures.ts)
 *
 * The empty handler is the defect, so the rule reads the handler's body rather
 * than the presence of `.catch(`. Proven able to fail: `probe()` below, and the
 * tree check went red on 2026-10-14 when the two `PresenceStage` call sites were
 * restored to `() => undefined`.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { resolve, join } from 'node:path';

const SRC = resolve(__dirname, '..');
const ANNOTATION = /play-refusal-ok/;

function walk(dir: string, out: string[] = []): string[] {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path, out);
    else if (/\.tsx?$/.test(path) && !path.includes(`${'/'}test/`)) out.push(path);
  }
  return out;
}

/**
 * `play()` calls on this line whose refusal goes nowhere.
 *
 * `next` exists for one legal shape: the promise is kept in a variable and
 * handled a line or two later (`hub/VizMarks.tsx` — `const attempt = el.play()`,
 * then `attempt.then(onPlayed, onRefused)`). Reading only the same line would
 * report that as a swallow.
 */
export function swallowedPlay(line: string, previous = '', next = ''): string[] {
  const found: string[] = [];
  for (const m of line.matchAll(/\.play\(\)/g)) {
    const rest = line.slice((m.index ?? 0) + m[0].length);
    const head = line.slice(0, m.index ?? 0);
    if (ANNOTATION.test(line) || ANNOTATION.test(previous)) continue;
    const kept = /(?:const|let|var)\s+(\w+)\s*=/.exec(head)?.[1];
    if (kept && new RegExp(`\\b${kept}\\s*\\.(then|catch)\\s*\\(`).test(next)) continue;
    if (/^\s*\.(then|catch)\s*\(\s*\(\s*\)\s*=>\s*(undefined|\{\s*\})\s*\)/.test(rest)) {
      found.push(line.trim().slice(0, 90));
      continue;
    }
    if (/\.(catch|then)\s*\(/.test(rest)) continue;         // a handler exists
    if (/\bawait\b/.test(head)) continue;                   // propagates to the caller
    found.push(line.trim().slice(0, 90));
  }
  return found;
}

describe('a refused play() is displayed', () => {
  it('has no media element started without a visible failure path', () => {
    const violations: string[] = [];
    for (const file of walk(SRC)) {
      const rel = file.slice(SRC.length + 1);
      const lines = readFileSync(file, 'utf8').split('\n');
      lines.forEach((line, i) => {
        const next = `${lines[i + 1] ?? ''}\n${lines[i + 2] ?? ''}`;
        for (const hit of swallowedPlay(line, lines[i - 1] ?? '', next)) violations.push(`${rel}:${i + 1} ${hit}`);
      });
    }
    expect(violations, `a play() refusal is swallowed:\n  ${violations.join('\n  ')}`).toEqual([]);
  });

  it('the check can fail — an empty handler and a bare call are both caught', () => {
    expect(swallowedPlay("void el.play().catch(() => undefined);").length).toBe(1);
    expect(swallowedPlay("void el.play().catch(() => {});").length).toBe(1);
    expect(swallowedPlay("el.play();").length).toBe(1);
    // handled shapes
    expect(swallowedPlay("await video.play();")).toEqual([]);
    expect(swallowedPlay("void el.play().catch((err) => setReason(String(err)));")).toEqual([]);
    expect(swallowedPlay("void el.play().then(() => setOk(true), () => setFailed(true));")).toEqual([]);
    // and the declared exception
    expect(swallowedPlay("// play-refusal-ok: frames still flow")).toEqual([]);
    expect(swallowedPlay("void el.play().catch(() => undefined);", "// play-refusal-ok: frames still flow")).toEqual([]);
  });
});
