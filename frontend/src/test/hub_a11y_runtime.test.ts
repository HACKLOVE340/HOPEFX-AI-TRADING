/**
 * §27 — the second enforcement point, measured rather than asserted.
 *
 * `hub_a11y_guard.test.ts` reads the source before anything renders. This file
 * drives `hub/a11yRuntime.ts`, which audits what actually reached the document.
 * The two are different claims: the first catches the next component written in
 * `hub/`, the second catches a class name assembled at runtime and a control
 * rendered by a dependency.
 *
 * Every case below is a rule that has to fail when it is broken:
 *
 *   1. a control under the 24px floor is reported, with the measurement in it
 *   2. a control of zero size is NOT reported — unmeasurable is not a pass
 *   3. a refused palette token is reported with the reason it was refused
 *   4. the same finding is reported once, not once per mutation
 *   5. nodes added after install are audited, and the returned function stops it
 *   6. a missing document is a no-op rather than an error
 */

import { afterEach, describe, expect, it, vi } from 'vitest';
import { FORBIDDEN_TEXT } from '../hub/a11yContrast';
import { MIN_TARGET_PX } from '../hub/a11yFocus';
import { auditA11y, installA11yContract, type Violation } from '../hub/a11yRuntime';

function sized(element: Element, px: number): void {
  element.getBoundingClientRect = () =>
    ({ width: px, height: px, top: 0, left: 0, right: px, bottom: px, x: 0, y: 0, toJSON: () => ({}) }) as DOMRect;
}

const mounted: HTMLElement[] = [];

function mount(html: string): HTMLElement {
  const host = document.createElement('div');
  host.innerHTML = html;
  document.body.appendChild(host);
  mounted.push(host);
  return host;
}

afterEach(() => {
  for (const host of mounted.splice(0)) host.remove();
  vi.restoreAllMocks();
});

describe('auditA11y', () => {
  it('reports a control below the hit-target floor, with its measurement', () => {
    const host = mount('<button aria-label="dismiss">x</button>');
    sized(host.querySelector('button')!, MIN_TARGET_PX - 2);

    const found = auditA11y(host);
    const hit = found.filter((v) => v.rule === 'hit-target');
    expect(hit).toHaveLength(1);
    expect(hit[0]!.where).toContain('dismiss');
    expect(hit[0]!.detail).toContain(`${MIN_TARGET_PX - 2}.0px`);
  });

  it('does not report a control it could not measure', () => {
    // jsdom returns a zero rect for everything it has not laid out. Reporting
    // that as "too small" would fail every test in the suite; reporting it as a
    // pass would make the rule untestable. It is neither.
    const host = mount('<button>unmeasured</button>');
    sized(host.querySelector('button')!, 0);

    expect(auditA11y(host).filter((v) => v.rule === 'hit-target')).toHaveLength(0);
  });

  it('does not report a control at or above the floor', () => {
    const host = mount('<button>large enough</button>');
    sized(host.querySelector('button')!, MIN_TARGET_PX);

    expect(auditA11y(host).filter((v) => v.rule === 'hit-target')).toHaveLength(0);
  });

  it('reports a refused palette token with the reason it was refused', () => {
    const [token, forbidden] = Object.entries(FORBIDDEN_TEXT)[0]!;
    const host = mount(`<span class="${token}">0.00%</span>`);

    const found = auditA11y(host).filter((v) => v.rule === 'forbidden-colour');
    expect(found).toHaveLength(1);
    expect(found[0]!.detail).toContain(forbidden.reason);
  });

  it('reports nothing for a clean subtree', () => {
    const host = mount('<button aria-label="ok">ok</button><span>plain</span>');
    for (const control of Array.from(host.querySelectorAll('button'))) sized(control, MIN_TARGET_PX + 8);

    expect(auditA11y(host)).toEqual([]);
  });
});

describe('installA11yContract', () => {
  it('reports the same finding once, however many mutations arrive', async () => {
    const host = mount('<button aria-label="dismiss">x</button>');
    const button = host.querySelector('button')!;
    sized(button, MIN_TARGET_PX - 4);

    const seen: Violation[][] = [];
    const stop = installA11yContract(host, (violations) => seen.push(violations));

    button.setAttribute('class', 'one');
    button.setAttribute('class', 'two');
    await new Promise((resolve) => setTimeout(resolve, 30));

    expect(stop).toBeTypeOf('function');
    expect(seen.length).toBeGreaterThanOrEqual(1);
    const reported = seen.flat().filter((v) => v.rule === 'hit-target');
    expect(reported).toHaveLength(1);
    stop();
  });

  it('audits a node that arrived after install', async () => {
    const host = mount('');
    const seen: Violation[][] = [];
    const stop = installA11yContract(host, (violations) => seen.push(violations));

    const late = document.createElement('button');
    late.setAttribute('aria-label', 'late');
    sized(late, MIN_TARGET_PX - 6);
    host.appendChild(late);
    await new Promise((resolve) => setTimeout(resolve, 30));

    expect(seen.flat().some((v) => v.where.includes('late'))).toBe(true);
    stop();
  });

  it('stops watching when the returned function is called', async () => {
    const host = mount('');
    const report = vi.fn();
    const stop = installA11yContract(host, report);
    stop();

    const late = document.createElement('button');
    late.setAttribute('aria-label', 'after-stop');
    sized(late, MIN_TARGET_PX - 6);
    host.appendChild(late);
    await new Promise((resolve) => setTimeout(resolve, 30));

    expect(report).not.toHaveBeenCalled();
  });

  it('is a no-op when there is no document to audit', () => {
    const report = vi.fn();
    const stop = installA11yContract(null, report);
    expect(report).not.toHaveBeenCalled();
    expect(() => stop()).not.toThrow();
  });
});
