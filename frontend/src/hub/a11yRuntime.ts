/**
 * hub/a11yRuntime.ts — the §27 contract, checked against the live DOM.
 *
 * `hub_a11y_guard.test.ts` reads the source and refuses five defect shapes
 * before they are rendered. That catches the next component, but only the ones
 * written in `hub/`, and only at the moment the suite runs. It proves nothing
 * about a class name assembled at runtime, a control rendered by a dependency,
 * or a file outside the directory — which is where the sixth defect will be.
 *
 * So the same contract has a second enforcement point: an audit of what is
 * actually in the document. Every rule here is one the source scan also holds,
 * stated once in `a11yFocus.ts` / `a11yContrast.ts` and imported rather than
 * repeated, because two copies of a floor is how the floor moves.
 *
 * ## What it does not do
 *
 * It does not fix anything and it does not throw. A control that measures 18px
 * has already been rendered by the time this runs, and taking it out of the DOM
 * under an operator's hand would be a worse fault than the one being reported.
 * Violations are logged once per element, and the panel keeps working.
 *
 * It also does not invent measurements. A rect of zero — jsdom, a hidden
 * element, a display:none ancestor — says nothing about a control's size, so
 * nothing is reported for it. "I could not measure this" is not a pass and it
 * is not a failure either; treating it as either is how a check starts lying in
 * whichever direction is convenient.
 */

import { FORBIDDEN_TEXT, textPalette } from './a11yContrast';
import { MIN_TARGET_PX } from './a11yFocus';

export type Rule = 'hit-target' | 'forbidden-colour';

export interface Violation {
  rule: Rule;
  /** A stable description of where it was found, for a log line. */
  where: string;
  detail: string;
}

/** Elements the hit-target floor applies to, per WCAG 2.1 AA (2.5.8). */
const CONTROLS = 'button, a[href], [role="button"], [role="link"], [role="tab"], [role="menuitem"]';

const FORBIDDEN_CLASSES = Object.keys(FORBIDDEN_TEXT);

function describe(element: Element): string {
  const id = element.getAttribute('id');
  if (id) return `${element.tagName.toLowerCase()}#${id}`;
  const label = element.getAttribute('aria-label');
  if (label) return `${element.tagName.toLowerCase()}[aria-label="${label.slice(0, 40)}"]`;
  const text = (element.textContent ?? '').trim().slice(0, 40);
  return text ? `${element.tagName.toLowerCase()} "${text}"` : element.tagName.toLowerCase();
}

function classListOf(element: Element): string[] {
  const value = element.getAttribute('class');
  return value ? value.split(/\s+/).filter(Boolean) : [];
}

/**
 * Everything wrong with this subtree, as measured now.
 *
 * Pure: it reads the DOM and returns findings. Nothing is logged, moved or
 * changed, which is what makes it usable from a test as well as from the app.
 */
export function auditA11y(root: ParentNode): Violation[] {
  const violations: Violation[] = [];

  for (const element of Array.from(root.querySelectorAll(CONTROLS))) {
    const rect = element.getBoundingClientRect();
    // Zero is "not measured", not "too small".
    if (!rect.width && !rect.height) continue;
    const smallest = Math.min(rect.width, rect.height);
    if (smallest > 0 && smallest < MIN_TARGET_PX) {
      violations.push({
        rule: 'hit-target',
        where: describe(element),
        detail: `measures ${smallest.toFixed(1)}px, below the ${MIN_TARGET_PX}px floor`,
      });
    }
  }

  for (const element of Array.from(root.querySelectorAll('*'))) {
    const hit = classListOf(element).find((name) => FORBIDDEN_CLASSES.includes(name));
    if (hit === undefined) continue;
    violations.push({
      rule: 'forbidden-colour',
      where: describe(element),
      detail: `${hit} — ${FORBIDDEN_TEXT[hit]!.reason}; the palette's readable alternative is ${textPalette('standard').strong}`,
    });
  }

  return violations;
}

/**
 * Audit the document now, and again after every mutation.
 *
 * Returns the function that stops it, so a component can own the lifetime. In a
 * document with no `MutationObserver` (jsdom without one, a server render) this
 * is a no-op rather than an error: a page that cannot be watched is not a page
 * that failed.
 */
export function installA11yContract(
  target: Document | Element | null = typeof document === 'undefined' ? null : document,
  report: (violations: Violation[]) => void = defaultReport,
): () => void {
  if (target === null) return () => undefined;

  const seen = new Set<string>();
  const check = (): void => {
    const fresh = auditA11y(target).filter((v) => {
      const key = `${v.rule}:${v.where}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
    if (fresh.length > 0) report(fresh);
  };

  check();

  const Observer = (target as Document).defaultView?.MutationObserver ?? globalThis.MutationObserver;
  if (typeof Observer === 'undefined') return () => undefined;

  const observer = new Observer(() => {
    // Debounced by the frame the browser was going to draw anyway: a list of
    // two hundred panels must not re-audit the document two hundred times.
    if (typeof requestAnimationFrame === 'undefined') {
      check();
      return;
    }
    requestAnimationFrame(check);
  });

  observer.observe(target as Document, { subtree: true, childList: true, attributes: true, attributeFilter: ['class'] });
  return () => observer.disconnect();
}

function defaultReport(violations: Violation[]): void {
  for (const violation of violations) {
    // WARN, not ERROR: the page still works, and an operator reading devtools
    // is the audience for this — the operator at the panel is not.
    console.warn(`a11y contract (${violation.rule}): ${violation.where} — ${violation.detail}`);
  }
}
