/**
 * The World Monitor card may not call an embedded third-party map "LIVE".
 *
 * The census clicked every control on `/geopolitical` and recorded the card's group selector and its
 * `↗ worldmonitor.app` door. Reading the source found the claim underneath them: the card printed
 *
 *     WORLD MONITOR  ● LIVE
 *
 * as **literal text**, in every state, on every load. The payload it renders carries no evidence for it —
 * `news/geopolitical_risk.py` builds `crisis_views` / `all_region_views` / `gold_relevant_views` as *URLs*
 * for the iframe, with no fetch time, no freshness and no confirmation that worldmonitor.app answers at all.
 * The page even has a state for "backend could not reach worldmonitor.app" — while the card, whenever it
 * *did* render, said LIVE.
 *
 * This is the same rule the `/nuclear` repair landed (`lib/nuclearProtocol.ts`): a label about liveness must
 * come from something that happened, not from having been written down. Here the something is the frame's
 * own load event, with a timer that turns silence into a visible state because a blocked cross-origin frame
 * may never fire one.
 *
 * Asserted as behaviour where it can be and as source where it cannot: jsdom never fires `load` for an
 * iframe it does not fetch, so the *derivation* (state → text) is tested through the component's source and
 * the strings, and the live proof is the browser run in `audit-2026-10/browser`.
 */
import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const read = (relative: string): string =>
  readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', relative), 'utf8');

const page = () => read('pages/GeopoliticalRiskPage.tsx');

/**
 * The file with its comments removed.
 *
 * The negative assertions below are about what the component *renders*. The comment explaining this repair
 * quotes the old label on purpose, so a naive source grep would fail on the explanation rather than on the
 * code — the same mistake as asserting a claim against a docstring instead of a signature.
 */
const pageCode = () =>
  page()
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/^\s*\/\/.*$/gm, '');

describe('the World Monitor card', () => {
  it('no longer prints a hardcoded LIVE', () => {
    const code = pageCode();
    expect(code).not.toMatch(/● LIVE/);
    // …and the pulse animation that made it look alive belongs to `loading`, not to a permanent dot.
    expect(code).not.toMatch(/liveDot\s*:\s*\{[^}]*animation:\s*'hk-pulse/);
  });

  it('derives its label from the frame that is actually on screen', () => {
    const source = page();
    expect(source).toMatch(/const \[mapStatus, setMapStatus\] = useState<'loading' \| 'loaded' \| 'stalled'>/);
    expect(source).toMatch(/onLoad=\{\(\) => setMapStatus\('loaded'\)\}/);
    // The timer is the part that matters: a blocked embed shows nothing, and silence must become a state.
    expect(source).toMatch(/setMapStatus\(\(state\) => \(state === 'loading' \? 'stalled' : state\)\)/);
  });

  it('says what each state means, including that the page cannot vouch for the site', () => {
    const source = page();
    expect(source).toMatch(/EMBEDDED · MAP LOADED/);
    expect(source).toMatch(/EMBED NOT LOADING/);
    expect(source).toMatch(/LOADING MAP…/);
    expect(source).toMatch(/cannot see whether that site's data is current/);
  });

  it('tells a screen reader which group is selected and where a door goes', () => {
    const source = page();
    // The group selector is a segmented control; without a pressed state it is three unlabelled buttons.
    expect(source).toMatch(/aria-pressed=\{tabGroup === g\}/);
    expect(source).toMatch(/aria-pressed=\{on\}/);
    expect(source).toMatch(/\(opens in a new tab\)/);
  });
});
